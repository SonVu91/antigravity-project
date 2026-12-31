"""Export Phase 2 LayoutPlans to clean AutoCAD R2018 DXF using real master_blocks.dxf."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, Optional, Tuple

import ezdxf
from ezdxf import bbox as ezdxf_bbox
from ezdxf.addons import Importer

from core.schemas import BrandStandards, LayoutPlan, PlacedBlock, SiteIR


def _ensure_custom_zone_block(
    doc: ezdxf.document.Drawing,
    block_name: str,
    w_mm: float,
    d_mm: float,
    label_text: str,
    layer: str,
) -> str:
    """Create a centered rectangular block for dynamic-sized zones (counter/kitchen/WC)."""
    unique_name = f"{block_name}_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name

    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    blk.add_lwpolyline(
        [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)],
        close=True,
        dxfattribs={"layer": layer},
    )
    # Cross hatch-like inner inset line for clarity
    inset = min(80.0, hw * 0.15, hd * 0.15)
    blk.add_lwpolyline(
        [(-hw + inset, -hd + inset), (hw - inset, -hd + inset), (hw - inset, hd - inset), (-hw + inset, hd - inset)],
        close=True,
        dxfattribs={"layer": layer},
    )
    blk.add_mtext(
        label_text,
        dxfattribs={
            "layer": "TEXT",
            "char_height": min(180.0, max(90.0, min(w_mm, d_mm) * 0.12)),
            "attachment_point": 5,  # Middle Center
            "insert": (0, 0),
        },
    )
    return unique_name


def _block_local_center(doc: ezdxf.document.Drawing, block_name: str) -> Tuple[float, float]:
    """Compute bounding-box center of a block definition in its local coordinates."""
    if block_name not in doc.blocks:
        return 0.0, 0.0
    try:
        ext = ezdxf_bbox.extents(doc.blocks.get(block_name), fast=True)
        if ext.has_data:
            return (
                0.5 * (ext.extmin.x + ext.extmax.x),
                0.5 * (ext.extmin.y + ext.extmax.y),
            )
    except Exception:
        pass
    return 0.0, 0.0


def export_layout_plan_dxf(
    site: SiteIR,
    plan: LayoutPlan,
    standards: BrandStandards,
    output_dxf: Path,
    master_blocks_dxf: Optional[Path] = None,
) -> Path:
    """Export a single LayoutPlan to a clean, editable R2018 DXF file."""
    output_dxf = Path(output_dxf).resolve()
    output_dxf.parent.mkdir(parents=True, exist_ok=True)

    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # mm

    # Setup standard layers
    wall_layer = standards.layers.get("wall_existing", "Tuong")
    furn_layer = standards.layers.get("furniture", "NOITHAT")
    dim_layer = standards.layers.get("dim", "DIM")
    text_layer = standards.layers.get("text_note", "TEXT")

    for lname, aci in [
        (wall_layer, 31),
        ("WALL_NEW", 1),
        ("PARTITION_NEW", 4),
        (furn_layer, 21),
        (dim_layer, 8),
        (text_layer, 7),
        ("SITE_OBSTACLE", 5),
        ("SITE_FRONTAGE", 3),
    ]:
        if lname not in doc.layers:
            doc.layers.add(lname, color=aci)

    # Import real blocks from master_blocks.dxf if available
    imported_blocks: set[str] = set()
    if master_blocks_dxf and Path(master_blocks_dxf).is_file():
        src_doc = ezdxf.readfile(str(master_blocks_dxf))
        needed = {b.block_name for b in plan.placed_blocks if b.block_name in src_doc.blocks}
        if needed:
            importer = Importer(src_doc, doc)
            for bn in needed:
                try:
                    importer.import_block(bn)
                    imported_blocks.add(bn)
                except Exception:
                    pass
            importer.finalize()

    msp = doc.modelspace()

    # 1. Draw site boundary, frontage, and obstacles
    msp.add_lwpolyline(
        site.boundary_polygon,
        close=True,
        dxfattribs={"layer": wall_layer},
    )
    msp.add_line(
        site.frontage_edge[0],
        site.frontage_edge[1],
        dxfattribs={"layer": "SITE_FRONTAGE"},
    )
    for obs in site.obstacles:
        msp.add_lwpolyline(
            obs.polygon,
            close=True,
            dxfattribs={"layer": "SITE_OBSTACLE"},
        )

    # 2. Place all blocks (preserving unexploded INSERT contract for Phase 3)
    center_cache: Dict[str, Tuple[float, float]] = {}
    zone_labels = {
        "PHO_COUNTER": "QUẦY PHỞ",
        "CASHIER": "THU NGÂN",
        "BACK_KITCHEN": "BẾP PHỤ & RỬA BÁT",
        "COMBINED_KITCHEN_COUNTER": "KHU BẾP & QUẦY CHUNG",
        "WC_ZONE": "WC",
    }

    for b in plan.placed_blocks:
        if b.role in ("TABLE_4", "TABLE_2", "TABLE_6") and b.block_name in imported_blocks:
            if b.block_name not in center_cache:
                center_cache[b.block_name] = _block_local_center(doc, b.block_name)
            lcx, lcy = center_cache[b.block_name]
            rad = math.radians(b.rotation_deg)
            rx = lcx * math.cos(rad) - lcy * math.sin(rad)
            ry = lcx * math.sin(rad) + lcy * math.cos(rad)
            ins_x = b.x - rx
            ins_y = b.y - ry
            msp.add_blockref(
                b.block_name,
                (round(ins_x, 2), round(ins_y, 2)),
                dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg},
            )
        else:
            lbl = zone_labels.get(b.role, b.role)
            blk_name = _ensure_custom_zone_block(
                doc, b.role, b.w_mm, b.d_mm, lbl, layer=furn_layer
            )
            msp.add_blockref(
                blk_name,
                (round(b.x, 2), round(b.y, 2)),
                dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg},
            )

    # 3. Basic overall dimensions & plan title header
    xs = [p[0] for p in site.boundary_polygon]
    ys = [p[1] for p in site.boundary_polygon]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    dim_w = msp.add_linear_dim(
        base=(min_x, min_y - 800.0),
        p1=(min_x, min_y),
        p2=(max_x, min_y),
        dxfattribs={"layer": dim_layer},
    )
    dim_w.render()
    dim_d = msp.add_linear_dim(
        base=(min_x - 800.0, min_y),
        p1=(min_x, min_y),
        p2=(min_x, max_y),
        angle=90,
        dxfattribs={"layer": dim_layer},
    )
    dim_d.render()

    brand_title = standards.brand_overrides.title_block_brand_text
    header_text = (
        f"{brand_title} — {plan.plan_id} ({plan.label})\\P"
        f"Tổng chỗ ngồi: {plan.total_seats} ghế | "
        f"Bàn 4: {plan.table_counts.get('TABLE_4', 0)} | "
        f"Bàn 2: {plan.table_counts.get('TABLE_2', 0)} | "
        f"Lối đi: {plan.min_aisle_mm:.0f}mm | "
        f"Chế độ tầng: {plan.floor_mode}"
    )
    msp.add_mtext(
        header_text,
        dxfattribs={
            "layer": text_layer,
            "char_height": 220.0,
            "insert": (min_x, max_y + 1100.0),
        },
    )

    doc.saveas(str(output_dxf))
    return output_dxf
