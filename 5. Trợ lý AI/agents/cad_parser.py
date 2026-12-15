"""Hybrid CAD 2D (.dwg/.dxf) & SketchUp Massing Parser + 2D Blueprint Renderer.

Supports:
- Mode 1 (CAD-to-3D): Auto-converts .dwg -> .dxf via ODA File Converter,
  parses exact mm geometry via ezdxf, and renders a numbered 2D blueprint PNG
  for Telegram Blueprint Confirmation & Vision QA.
- Mode 2 (Massing-to-Detail): Converts selected SketchUp Bounding Boxes into
  a SpatialLayout ready for parametric detailing.
"""
from __future__ import annotations

import math
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

import ezdxf
import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt

from config.schemas.models import (
    BriefItem,
    DimensionsMM,
    Point3DMM,
    SelectionItem,
    SpatialLayout,
    WallSegment2D,
)

# DXF $INSUNITS to mm conversion table
_INSUNITS_TO_MM = {
    0: 1.0,      # Unitless (assume mm in Vietnamese interior CAD)
    1: 25.4,     # Inches
    2: 304.8,    # Feet
    4: 1.0,      # Millimeters
    5: 10.0,     # Centimeters
    6: 1000.0,   # Meters
}

_CATEGORY_KEYWORDS = {
    "kitchen_cabinet": ["bep", "kitchen", "tu bep", "tu_bep", "island"],
    "wardrobe": ["tu ao", "tu_ao", "wardrobe", "closet", "thay do"],
    "tv_console": ["ke tv", "tv", "console", "tivi"],
    "wall_panel": ["vach", "panel", "nan", "op"],
    "sofa": ["sofa", "salon", "couch"],
    "bed": ["giuong", "bed"],
    "dining_table": ["ban an", "dining"],
    "study_desk": ["ban lam viec", "desk", "ban hoc"],
}

_PROXY_CATEGORIES = {"sofa", "bed", "dining_table"}


def _guess_category(name: str) -> tuple[str, str]:
    low = name.lower()
    for cat, kws in _CATEGORY_KEYWORDS.items():
        if any(k in low for k in kws):
            build_type = "smart_proxy" if cat in _PROXY_CATEGORIES else "parametric_ruby"
            return cat, build_type
    return "cabinet", "parametric_ruby"


def convert_dwg_to_dxf(dwg_path: str | Path, output_dir: str | Path | None = None) -> Path:
    """Convert .dwg to .dxf using headless ODA File Converter."""
    src = Path(dwg_path)
    if not src.exists():
        raise FileNotFoundError(f"Không tìm thấy file CAD: {src}")
    if src.suffix.lower() == ".dxf":
        return src

    out_dir = Path(output_dir) if output_dir else Path(tempfile.mkdtemp(prefix="ag_dxf_"))
    out_dir.mkdir(parents=True, exist_ok=True)
    out_dxf = out_dir / f"{src.stem}.dxf"

    oda_exe = Path(os.getenv("ODA_CONVERTER_PATH", r"C:\Program Files\ODA\ODAFileConverter\ODAFileConverter.exe"))
    if oda_exe.exists():
        subprocess.run(
            [str(oda_exe), str(src.parent), str(out_dir), "ACAD2018", "DXF", "0", "1", src.name],
            check=True,
            timeout=90,
        )
        if out_dxf.exists():
            return out_dxf

    # Native AutoCAD 2022 COM fallback (no ODA File Converter required!)
    try:
        from bridges.autocad_bridge import export_dwg_to_dxf_via_autocad
        return export_dwg_to_dxf_via_autocad(src, out_dxf)
    except Exception as exc:
        raise RuntimeError(
            f"Không chuyển được .dwg → .dxf (chưa cài ODA và AutoCAD COM báo lỗi: {exc}). "
            "Hãy mở AutoCAD 2022 hoặc xuất file sang .dxf."
        ) from exc


def parse_dxf_geometry(
    dxf_path: str | Path,
    project_id: str = "PRJ_CAD",
    ceiling_height_mm: float = 2700.0,
) -> SpatialLayout:
    """Extract walls, room text labels, and furniture blocks from a DXF file in mm."""
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    insunits = int(doc.header.get("$INSUNITS", 4))
    scale = _INSUNITS_TO_MM.get(insunits, 1.0)

    walls: list[WallSegment2D] = []
    rooms: list[dict[str, Any]] = []
    items: list[BriefItem] = []

    wall_idx = 0
    item_idx = 0

    for entity in msp:
        etype = entity.dxftype()
        layer = (entity.dxf.layer or "0").strip()
        layer_low = layer.lower()

        if etype == "LINE":
            s = entity.dxf.start
            e = entity.dxf.end
            length = math.hypot((e.x - s.x) * scale, (e.y - s.y) * scale)
            if length >= 100.0 and ("wall" in layer_low or "tuong" in layer_low or layer_low in {"0", "arch", "a-wall"}):
                wall_idx += 1
                walls.append(
                    WallSegment2D(
                        wall_id=f"W_{wall_idx:03d}",
                        start_mm=(round(s.x * scale, 1), round(s.y * scale, 1)),
                        end_mm=(round(e.x * scale, 1), round(e.y * scale, 1)),
                        thickness_mm=110.0,
                        height_mm=ceiling_height_mm,
                    )
                )

        elif etype == "LWPOLYLINE":
            pts = [(round(p[0] * scale, 1), round(p[1] * scale, 1)) for p in entity.get_points("xy")]
            if len(pts) < 2:
                continue
            if "furn" in layer_low or "noi" in layer_low or "do" in layer_low:
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                w_mm = max(xs) - min(xs)
                d_mm = max(ys) - min(ys)
                if w_mm >= 200 and d_mm >= 150:
                    item_idx += 1
                    cat, build_type = _guess_category(layer)
                    items.append(
                        BriefItem(
                            item_id=f"ITEM_{item_idx:02d}",
                            category=cat,
                            build_type=build_type,
                            dimensions_mm=DimensionsMM(width=round(w_mm, 1), depth=round(d_mm, 1), height=820.0),
                            position_mm=Point3DMM(x=min(xs), y=min(ys), z=0.0),
                        )
                    )
            else:
                pairs = list(zip(pts, pts[1:]))
                if entity.closed and len(pts) >= 3:
                    pairs.append((pts[-1], pts[0]))
                for p1, p2 in pairs:
                    if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) >= 100.0:
                        wall_idx += 1
                        walls.append(
                            WallSegment2D(
                                wall_id=f"W_{wall_idx:03d}",
                                start_mm=p1,
                                end_mm=p2,
                                thickness_mm=110.0,
                                height_mm=ceiling_height_mm,
                            )
                        )

        elif etype in ("TEXT", "MTEXT"):
            txt = (entity.dxf.text if etype == "TEXT" else entity.plain_text()).strip()
            if txt and len(txt) <= 40:
                ins = entity.dxf.insert
                rooms.append(
                    {
                        "label": txt,
                        "position_mm": [round(ins.x * scale, 1), round(ins.y * scale, 1)],
                        "layer": layer,
                    }
                )

        elif etype == "INSERT":
            bname = str(entity.dxf.name)
            ins = entity.dxf.insert
            cat, build_type = _guess_category(f"{layer} {bname}")
            item_idx += 1
            items.append(
                BriefItem(
                    item_id=f"ITEM_{item_idx:02d}",
                    category=cat,
                    build_type=build_type,
                    custom_requirements=f"Block CAD: {bname}",
                    dimensions_mm=DimensionsMM(width=1800.0, depth=600.0, height=820.0),
                    position_mm=Point3DMM(x=round(ins.x * scale, 1), y=round(ins.y * scale, 1), z=0.0),
                    rotation_deg=round(float(getattr(entity.dxf, "rotation", 0.0)), 1),
                )
            )

    return SpatialLayout(
        project_id=project_id,
        source_file=str(dxf_path),
        input_mode="cad_2d",
        ceiling_height_mm=ceiling_height_mm,
        rooms=rooms,
        walls=walls,
        items=items,
    )


def parse_sketchup_selection(
    selection_items: list[SelectionItem],
    project_id: str = "PRJ_MASSING",
    ceiling_height_mm: float = 2700.0,
) -> SpatialLayout:
    """Mode 2 (Massing-to-Detail): Build a SpatialLayout from selected SketchUp groups."""
    items: list[BriefItem] = []
    for idx, sel in enumerate(selection_items, start=1):
        cat, build_type = _guess_category(f"{sel.tag} {sel.name}")
        w = max(sel.bbox.width_mm, 50.0)
        d = max(sel.bbox.depth_mm, 50.0)
        h = max(sel.bbox.height_mm, 50.0)
        items.append(
            BriefItem(
                item_id=f"MASS_{idx:02d}",
                category=cat,
                build_type=build_type,
                custom_requirements=f"Từ khối thô SketchUp: {sel.name}",
                dimensions_mm=DimensionsMM(width=w, depth=d, height=h),
                position_mm=sel.bbox.min_pt,
            )
        )
    return SpatialLayout(
        project_id=project_id,
        input_mode="sketchup_massing",
        ceiling_height_mm=ceiling_height_mm,
        items=items,
    )


def render_blueprint_png(layout: SpatialLayout, output_path: str | Path) -> Path:
    """Render a clean numbered 2D blueprint PNG for Telegram Blueprint Confirmation."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(10, 8), dpi=140)
    ax.set_facecolor("#FAFAFA")
    ax.set_aspect("equal", adjustable="datalim")
    ax.grid(True, linestyle="--", alpha=0.35)

    for wall in layout.walls:
        ax.plot(
            [wall.start_mm[0], wall.end_mm[0]],
            [wall.start_mm[1], wall.end_mm[1]],
            color="#222222",
            linewidth=2.8,
        )

    for idx, item in enumerate(layout.items, start=1):
        x = item.position_mm.x
        y = item.position_mm.y
        w = item.dimensions_mm.width
        d = item.dimensions_mm.depth
        color = "#4A90E2" if item.build_type == "smart_proxy" else "#D9822B"
        rect = patches.Rectangle((x, y), w, d, linewidth=1.5, edgecolor=color, facecolor=color, alpha=0.30)
        ax.add_patch(rect)
        ax.text(
            x + w / 2.0,
            y + d / 2.0,
            f"#{idx}\n{item.category}\n{int(w)}x{int(d)}",
            ha="center",
            va="center",
            fontsize=8,
            fontweight="bold",
            color="#111111",
        )

    for room in layout.rooms:
        pos = room.get("position_mm", [0, 0])
        ax.text(pos[0], pos[1], room.get("label", ""), fontsize=9, color="#1F4E79", fontweight="bold")

    ax.set_title(
        f"Blueprint Review: {layout.project_id} | Trần: {int(layout.ceiling_height_mm)}mm | "
        f"Tường: {len(layout.walls)} | Đồ: {len(layout.items)}",
        fontsize=11,
        fontweight="bold",
    )
    ax.set_xlabel("X (mm)")
    ax.set_ylabel("Y (mm)")
    plt.tight_layout()
    fig.savefig(str(out))
    plt.close(fig)
    layout.blueprint_image_path = str(out)
    return out
