"""Stage 3: Technical Drawing Auto-Deployer (MB-01..MB-04 in 1 Model Space DXF + BOQ.xlsx).

Reads back the architect-approved `layout_chot.dxf` (respecting unexploded standard blocks),
applies active BrandStandards/BrandOverrides (e.g., Phở Lý Quốc Sư or Phở Bát Đàn),
generates MB-01..MB-04 side-by-side in Model Space with standard TitleBlocks,
audits against Top 3 real reference projects, and exports BOQ.xlsx.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import ezdxf
from ezdxf import bbox as ezdxf_bbox
from ezdxf.addons import Importer

from core.autocad_bridge import plot_dxf_sheets_to_pdf
from core.boq_exporter import export_boq_xlsx
from core.dxf_exporter import draw_architectural_shell
from core.dxf_ingestor import classify_block_role
from core.reference_auditor import BenchmarkScorecard, audit_tech_drawing_against_references
from core.schemas import BrandStandards, TechDrawingSet
from core.site_parser import read_dxf_lenient


@dataclass
class ApprovedItem:
    role: str
    block_name: str
    x: float
    y: float
    cx: float
    cy: float
    rotation_deg: float
    w_mm: float
    d_mm: float
    seats: int
    layer: str


@dataclass
class ApprovedLayoutData:
    boundary_pts: List[Tuple[float, float]]
    obstacles: List[List[Tuple[float, float]]]
    new_walls: List[List[Tuple[float, float]]]
    new_partitions: List[List[Tuple[float, float]]]
    items: List[ApprovedItem]
    warnings: List[str] = field(default_factory=list)
    kitchen_mode: str = "SPLIT_COUNTER_KITCHEN"


def _classify_approved_block(block_name: str, standards: BrandStandards) -> Optional[str]:
    """Match block name against standards.blocks_catalog or dynamic zone block prefixes."""
    for role, bspec in standards.blocks_catalog.items():
        if bspec.block_name == block_name:
            return role

    upper = block_name.upper()
    for prefix in (
        "COMBINED_KITCHEN_COUNTER",
        "SERVE_COUNTER",
        "PHO_COUNTER",
        "BACK_KITCHEN",
        "GAS_STOVE",
        "BONE_POT",
        "SPICE_RACK",
        "RICE_COOKER",
        "CHOPPING_TABLE",
        "PREP_TABLE",
        "DISHWASHER_POSEIDON",
        "DISHWASHER_ULTRA18",
        "DRYER_CABINET",
        "FLOOR_WASH_AREA",
        "DISH_RACK",
        "FREEZER",
        "FRIDGE_KITCHEN",
        "CASHIER",
        "WC_ZONE",
        "THAN_TAI",
        "DRINK_FRIDGE",
        "DISHWASH_ZONE",
        "LOGO_WALL",
    ):
        if upper.startswith(prefix):
            return prefix

    # Architectural door / sliding door / glass partition library blocks (AP_CUA)
    if (
        upper.startswith(("D1", "D2", "S1_", "S2_", "S3_", "S4_", "VK"))
        and ("_PLAN" in upper or "SLIDE" in upper)
    ):
        return "ARCH_DOOR_GLASS"

    return classify_block_role(block_name)


def read_approved_layout_dxf(
    approved_dxf: Path,
    standards: BrandStandards,
) -> ApprovedLayoutData:
    """Read back architect-edited `layout_chot.dxf` and flag any unrecognized INSERTs."""
    approved_dxf = Path(approved_dxf).resolve()
    doc, _ = read_dxf_lenient(approved_dxf)
    msp = doc.modelspace()

    wall_layer = standards.layers.get("wall_existing", "Tuong").lower()
    boundary_candidates: List[List[Tuple[float, float]]] = []
    obstacles: List[List[Tuple[float, float]]] = []
    new_walls: List[List[Tuple[float, float]]] = []
    new_partitions: List[List[Tuple[float, float]]] = []
    items: List[ApprovedItem] = []
    warnings: List[str] = []

    cache = ezdxf_bbox.Cache()

    for ent in msp:
        etype = ent.dxftype()
        layer = ent.dxf.get("layer", "0")
        layer_low = layer.lower()

        if etype == "LWPOLYLINE":
            pts = [(float(p[0]), float(p[1])) for p in ent.get_points("xy")]
            if len(pts) < 2:
                continue
            if layer_low in (wall_layer, "site_boundary", "tuong"):
                if len(pts) >= 3:
                    boundary_candidates.append(pts)
            elif layer_low == "site_obstacle":
                if len(pts) >= 3:
                    obstacles.append(pts)
            elif layer_low == "wall_new":
                new_walls.append(pts)
            elif layer_low == "partition_new":
                new_partitions.append(pts)

        elif etype == "INSERT":
            bname = ent.dxf.name
            role = _classify_approved_block(bname, standards)
            ins_pt = ent.dxf.insert
            rot = float(ent.dxf.get("rotation", 0.0) or 0.0)

            w_mm, d_mm = 0.0, 0.0
            cx, cy = float(ins_pt.x), float(ins_pt.y)
            try:
                ext = ezdxf_bbox.extents([ent], cache=cache, fast=True)
                if ext.has_data:
                    w_mm = round(abs(ext.extmax.x - ext.extmin.x), 1)
                    d_mm = round(abs(ext.extmax.y - ext.extmin.y), 1)
                    cx = round(0.5 * (ext.extmin.x + ext.extmax.x), 1)
                    cy = round(0.5 * (ext.extmin.y + ext.extmax.y), 1)
            except Exception:
                pass

            if role is None:
                warnings.append(
                    f"Block lạ chưa nhận diện '{bname}' trên layer '{layer}' tại ({ins_pt.x:.0f}, {ins_pt.y:.0f})"
                )
                continue

            seats = 4 if role == "TABLE_4" else (2 if role == "TABLE_2" else (6 if role == "TABLE_6" else 0))
            items.append(
                ApprovedItem(
                    role=role,
                    block_name=bname,
                    x=round(float(ins_pt.x), 1),
                    y=round(float(ins_pt.y), 1),
                    cx=cx,
                    cy=cy,
                    rotation_deg=round(rot, 1),
                    w_mm=w_mm,
                    d_mm=d_mm,
                    seats=seats,
                    layer=layer,
                )
            )

    if not boundary_candidates:
        # Fallback bounding box from items
        xs = [it.cx for it in items] or [0.0, 6000.0]
        ys = [it.cy for it in items] or [0.0, 12000.0]
        boundary_pts = [
            (min(xs) - 1000, min(ys) - 1000),
            (max(xs) + 1000, min(ys) - 1000),
            (max(xs) + 1000, max(ys) + 1000),
            (min(xs) - 1000, max(ys) + 1000),
        ]
    else:
        # Largest closed polygon by bbox area
        def _area_est(pts: List[Tuple[float, float]]) -> float:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            return (max(xs) - min(xs)) * (max(ys) - min(ys))

        boundary_pts = max(boundary_candidates, key=_area_est)

    roles_present = {it.role for it in items}
    kitchen_mode = (
        "COMBINED_KITCHEN_COUNTER"
        if "COMBINED_KITCHEN_COUNTER" in roles_present
        else "SPLIT_COUNTER_KITCHEN"
    )

    return ApprovedLayoutData(
        boundary_pts=boundary_pts,
        obstacles=obstacles,
        new_walls=new_walls,
        new_partitions=new_partitions,
        items=items,
        warnings=warnings,
        kitchen_mode=kitchen_mode,
    )


def _ensure_symbol_block(doc: ezdxf.document.Drawing, name: str, radius: float, label: str, layer: str) -> str:
    if name in doc.blocks:
        return name
    blk = doc.blocks.new(name=name)
    blk.add_circle((0, 0), radius=radius, dxfattribs={"layer": layer})
    blk.add_line((-radius, 0), (radius, 0), dxfattribs={"layer": layer})
    blk.add_line((0, -radius), (0, radius), dxfattribs={"layer": layer})
    blk.add_mtext(
        label,
        dxfattribs={
            "layer": "TEXT",
            "char_height": max(70.0, radius * 0.7),
            "insert": (radius + 60.0, 0),
        },
    )
    return name


STANDARD_PRINT_SCALES = (50, 75, 100, 125, 150, 200)
TITLEBLOCK_PAPER_W = 420.26
TITLEBLOCK_PAPER_H = 297.19


def _compute_titleblock_scale(site_w: float, site_h: float) -> float:
    """Choose standard architectural print scale so site + notes fit inside A3 clean zone."""
    for s in STANDARD_PRINT_SCALES:
        if (site_w + 3200.0) <= 340.0 * s and (site_h + 2600.0) <= 270.0 * s:
            return float(s)
    req = max((site_w + 3200.0) / 340.0, (site_h + 2600.0) / 270.0)
    return float(max(50, math.ceil(req)))


def _place_standard_titleblock(
    msp,
    tb_block_name: str,
    x_off: float,
    y_off: float,
    scale: float,
    sheet_code: str,
    sheet_title: str,
    brand_title: str,
    project_name: str,
    subtitle: str,
    layer_frame: str = "KHUNG_TEN",
    text_layer: str = "TEXT",
) -> None:
    """Insert standard A3 TitleBlock block with 3 ATTDEFs + clean Unicode MTEXT overlay."""
    blk_ref = msp.add_blockref(
        tb_block_name,
        (x_off, y_off),
        dxfattribs={"layer": layer_frame, "xscale": scale, "yscale": scale},
    )
    blk_ref.add_auto_attribs(
        {
            "KIHIEU": sheet_code,
            "TILE1": f"1:{int(scale)}",
            "HOSO": "T.K.B.V.T.C",
        }
    )
    # Unicode MTEXT inside the right-hand Drawing Title box (x in [365..416], y in [31..55])
    # Ensures 100% readable Unicode text on rebranding (e.g., PHỞ BÁT ĐÀN) without overlapping plan
    msp.add_mtext(
        f"{sheet_title}\\P{brand_title}\\P{subtitle}\\PCÔNG TRÌNH: {project_name.upper()}\\PKÝ HIỆU: {sheet_code} | TỶ LỆ: 1:{int(scale)}",
        dxfattribs={
            "layer": text_layer,
            "char_height": round(1.85 * scale, 1),
            "width": round(51.0 * scale, 1),
            "insert": (round(x_off + 365.0 * scale, 1), round(y_off + 55.0 * scale, 1)),
        },
    )


def _draw_sheet_frame(
    msp,
    x_off: float,
    y_off: float,
    frame_w: float,
    frame_h: float,
    sheet_code: str,
    sheet_title: str,
    brand_title: str,
    project_name: str,
    subtitle: str,
    layer_frame: str = "KHUNG_TEN",
) -> None:
    """Draw uniform Model Space sheet border + branded TitleBlock strip at bottom."""
    # Outer border
    msp.add_lwpolyline(
        [
            (x_off, y_off),
            (x_off + frame_w, y_off),
            (x_off + frame_w, y_off + frame_h),
            (x_off, y_off + frame_h),
        ],
        close=True,
        dxfattribs={"layer": layer_frame},
    )
    # TitleBlock strip at bottom (height 1800 mm)
    tb_h = 1800.0
    msp.add_line(
        (x_off, y_off + tb_h),
        (x_off + frame_w, y_off + tb_h),
        dxfattribs={"layer": layer_frame},
    )
    # Vertical dividers inside TitleBlock
    d1 = x_off + frame_w * 0.35
    d2 = x_off + frame_w * 0.80
    msp.add_line((d1, y_off), (d1, y_off + tb_h), dxfattribs={"layer": layer_frame})
    msp.add_line((d2, y_off), (d2, y_off + tb_h), dxfattribs={"layer": layer_frame})

    # Brand block (left cell)
    msp.add_mtext(
        f"{brand_title}\\P{subtitle}",
        dxfattribs={
            "layer": "TEXT",
            "char_height": 260.0,
            "insert": (x_off + 250.0, y_off + tb_h - 300.0),
        },
    )
    # Sheet title (middle cell)
    msp.add_mtext(
        f"{sheet_title}\\PCÔNG TRÌNH: {project_name.upper()}",
        dxfattribs={
            "layer": "TEXT",
            "char_height": 260.0,
            "insert": (d1 + 250.0, y_off + tb_h - 300.0),
        },
    )
    # Sheet code & scale (right cell)
    msp.add_mtext(
        f"KÝ HIỆU: {sheet_code}\\PTỶ LỆ: 1:50",
        dxfattribs={
            "layer": "TEXT",
            "char_height": 280.0,
            "insert": (d2 + 250.0, y_off + tb_h - 300.0),
        },
    )


def _compute_entrance_center_x(data: ApprovedLayoutData) -> float:
    """Compute entrance center X clear of front counter/cashier/combined kitchen blocks."""
    bxs = [p[0] for p in data.boundary_pts]
    bys = [p[1] for p in data.boundary_pts]
    min_x, max_x = min(bxs), max(bxs)
    min_y = min(bys)
    entrance_cx = 0.5 * (min_x + max_x)
    front_blocks = [
        it for it in data.items
        if it.role in ("PHO_COUNTER", "CASHIER", "COMBINED_KITCHEN_COUNTER")
        and (it.cy - it.d_mm / 2.0) < (min_y + 1500.0)
    ]
    if front_blocks:
        fb_min_x = min(it.cx - it.w_mm / 2.0 for it in front_blocks)
        fb_max_x = max(it.cx + it.w_mm / 2.0 for it in front_blocks)
        left_gap = fb_min_x - min_x
        right_gap = max_x - fb_max_x
        if right_gap >= left_gap:
            entrance_cx = fb_max_x + right_gap / 2.0
        else:
            entrance_cx = min_x + left_gap / 2.0
    return entrance_cx


def _draw_base_architecture(
    msp,
    data: ApprovedLayoutData,
    dx: float,
    dy: float,
    wall_layer: str,
    entrance_center_x: Optional[float] = None,
) -> None:
    draw_architectural_shell(
        msp=msp,
        boundary_polygon=data.boundary_pts,
        obstacles=data.obstacles,
        wall_layer=wall_layer,
        door_layer="A-Cua",
        dx=dx,
        dy=dy,
        entrance_center_x=entrance_center_x,
    )


def _render_dxf_preview_png(dxf_path: Path, png_path: Path, dpi: int = 160) -> Optional[Path]:
    """Render a DXF file to a PNG preview image using headless matplotlib (Agg)."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        from ezdxf.addons.drawing import matplotlib as ezdxf_mpl

        preview_doc = ezdxf.readfile(str(dxf_path))
        ezdxf_mpl.qsave(preview_doc.modelspace(), str(png_path), dpi=dpi)
        return png_path if png_path.is_file() else None
    except Exception:
        return None


def generate_technical_drawings(
    approved_layout_dxf: Path,
    standards: BrandStandards,
    output_dir: Path,
    project_name: str = "du_an_moi",
    master_blocks_dxf: Optional[Path] = None,
    reference_brand_dir: Optional[Path] = None,
) -> Tuple[TechDrawingSet, BenchmarkScorecard]:
    """Generate 1 combined Model Space DXF (MB-01..MB-04) + BOQ.xlsx + Phase 3 Scorecard."""
    approved_layout_dxf = Path(approved_layout_dxf).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    data = read_approved_layout_dxf(approved_layout_dxf, standards)
    src_layout_doc = ezdxf.readfile(str(approved_layout_dxf))

    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # mm

    # Setup standard layers
    wall_layer = standards.layers.get("wall_existing", "Tuong")
    furn_layer = standards.layers.get("furniture", "NOITHAT")
    dim_layer = standards.layers.get("dim", "DIM")
    text_layer = standards.layers.get("text_note", "TEXT")
    mep_elec_layer = standards.layers.get("mep_electric", "MEP_ELECTRIC")
    mep_plumb_layer = standards.layers.get("mep_plumbing", "MEP_PLUMBING")
    ceil_layer = standards.layers.get("ceiling_lighting", "CEILING_LIGHTING")

    for lname, aci in [
        (wall_layer, 31),
        ("WALL_OUTER", 31),
        ("WALL_NEW", 1),
        ("PARTITION_NEW", 4),
        (furn_layer, 21),
        ("A-Cua", 3),
        (dim_layer, 8),
        (text_layer, 7),
        (mep_elec_layer, 1),
        (mep_plumb_layer, 5),
        (ceil_layer, 2),
        ("HVAC_EXHAUST", 6),
        ("SITE_OBSTACLE", 8),
        ("KHUNG_TEN", 7),
        ("HATCH", 252),
    ]:
        if lname not in doc.layers:
            doc.layers.add(lname, color=aci)

    # Import blocks from approved layout DXF (so all furniture/zone blocks match 100%)
    needed_layout_blocks = {it.block_name for it in data.items if it.block_name in src_layout_doc.blocks}
    if needed_layout_blocks:
        imp_layout = Importer(src_layout_doc, doc)
        for bn in needed_layout_blocks:
            try:
                imp_layout.import_block(bn)
            except Exception:
                pass
        imp_layout.finalize()

    # Import MEP / Lighting / Fan / TitleBlock blocks from master_blocks.dxf
    mep_block_map: Dict[str, str] = {}
    tb_block_name: Optional[str] = None
    if master_blocks_dxf and Path(master_blocks_dxf).is_file():
        mb_doc = ezdxf.readfile(str(master_blocks_dxf))
        mep_roles = ["OUTLET", "FAN_WALL", "FAN_CEILING", "LIGHT_DOWNLIGHT", "FLOOR_DRAIN", "FAUCET_SINK"]
        to_import = []
        for r in mep_roles:
            bspec = standards.blocks_catalog.get(r)
            if bspec and bspec.block_name in mb_doc.blocks:
                mep_block_map[r] = bspec.block_name
                if bspec.block_name not in doc.blocks:
                    to_import.append(bspec.block_name)
        tb_spec = standards.blocks_catalog.get("TITLE_BLOCK")
        if tb_spec and tb_spec.block_name in mb_doc.blocks:
            tb_block_name = tb_spec.block_name
            if tb_block_name not in doc.blocks:
                to_import.append(tb_block_name)
        if to_import:
            imp_mb = Importer(mb_doc, doc)
            for bn in to_import:
                try:
                    imp_mb.import_block(bn)
                except Exception:
                    pass
            imp_mb.finalize()
            # Normalize any imported MEP symbol block whose geometry is far from (0, 0) (e.g. 'Thoát sàn')
            for r, bn in mep_block_map.items():
                if bn in doc.blocks:
                    blk_def = doc.blocks.get(bn)
                    try:
                        bext = ezdxf_bbox.extents(blk_def, fast=True)
                        if bext.has_data:
                            bcx = 0.5 * (bext.extmin.x + bext.extmax.x)
                            bcy = 0.5 * (bext.extmin.y + bext.extmax.y)
                            if abs(bcx) > 2000.0 or abs(bcy) > 2000.0:
                                blk_def.base_point = (bcx, bcy, 0.0)
                    except Exception:
                        pass

    use_std_titleblock = bool(tb_block_name and tb_block_name in doc.blocks)

    # Fallback clean symbol blocks for any MEP/lighting symbols not in master_blocks.dxf
    sym_outlet = mep_block_map.get("OUTLET") or _ensure_symbol_block(doc, "SYM_OUTLET", 120.0, "OC", mep_elec_layer)
    sym_3phase_32a = _ensure_symbol_block(doc, "SYM_MEP_3P_32A", 160.0, "3P-32A", mep_elec_layer)
    sym_3phase_40a = _ensure_symbol_block(doc, "SYM_MEP_3P_40A", 180.0, "3P-40A", mep_elec_layer)
    sym_panel_60a = _ensure_symbol_block(doc, "SYM_TD_BEP_60A", 200.0, "TD-BEP 3P-60A", mep_elec_layer)
    sym_drain = mep_block_map.get("FLOOR_DRAIN") or _ensure_symbol_block(doc, "SYM_FLOOR_DRAIN", 110.0, "TS", mep_plumb_layer)
    sym_faucet = mep_block_map.get("FAUCET_SINK") or _ensure_symbol_block(doc, "SYM_WATER_SUPPLY", 110.0, "CN", mep_plumb_layer)
    sym_grease = _ensure_symbol_block(doc, "SYM_GREASE_TRAP", 220.0, "BAY MO", mep_plumb_layer)
    sym_pendant = _ensure_symbol_block(doc, "SYM_LIGHT_PENDANT", 140.0, "DT", ceil_layer)
    sym_downlight = mep_block_map.get("LIGHT_DOWNLIGHT") or _ensure_symbol_block(doc, "SYM_DOWNLIGHT", 100.0, "DL", ceil_layer)
    sym_fan = mep_block_map.get("FAN_WALL") or _ensure_symbol_block(doc, "SYM_FAN_WALL", 180.0, "Q", ceil_layer)

    # Compute uniform sheet frame dimensions in Model Space
    bxs = [p[0] for p in data.boundary_pts]
    bys = [p[1] for p in data.boundary_pts]
    site_min_x, site_max_x = min(bxs), max(bxs)
    site_min_y, site_max_y = min(bys), max(bys)
    site_w = site_max_x - site_min_x
    site_h = site_max_y - site_min_y

    if use_std_titleblock:
        tb_scale = _compute_titleblock_scale(site_w, site_h)
        frame_w = TITLEBLOCK_PAPER_W * tb_scale
        frame_h = TITLEBLOCK_PAPER_H * tb_scale
        sheet_pitch_x = frame_w + 2500.0
    else:
        tb_scale = 50.0
        frame_w = max(15000.0, site_w + 6500.0)
        frame_h = max(11000.0, site_h + 5200.0)
        sheet_pitch_x = frame_w + 2500.0

    brand_title = standards.brand_overrides.title_block_brand_text
    logo_wall_text = standards.brand_overrides.logo_wall_text
    subtitle = standards.brand_overrides.project_subtitle

    msp = doc.modelspace()
    mep_counts: Counter[str] = Counter()

    def sheet_origin(idx: int) -> Tuple[float, float, float, float]:
        fx = idx * sheet_pitch_x
        fy = 0.0
        if use_std_titleblock:
            # Center site + right-side notes inside clean drawing zone [10*s..350*s] x [12*s..285*s]
            zone_x0 = fx + 10.0 * tb_scale
            zone_y0 = fy + 12.0 * tb_scale
            zone_w = 340.0 * tb_scale
            zone_h = 273.0 * tb_scale
            left_dim_pad = 900.0
            right_note_w = 2200.0
            bottom_dim_pad = 900.0
            content_w = left_dim_pad + site_w + right_note_w
            content_h = bottom_dim_pad + site_h
            x_margin = max(0.0, (zone_w - content_w) / 2.0)
            y_margin = max(0.0, (zone_h - content_h) / 2.0)
            dx = zone_x0 + x_margin + left_dim_pad - site_min_x
            dy = zone_y0 + y_margin + bottom_dim_pad - site_min_y
        else:
            # Fallback: place site inside upper-left area of the manual frame (above TitleBlock)
            dx = fx + 2200.0 - site_min_x
            dy = fy + 2800.0 - site_min_y
        return fx, fy, dx, dy

    def draw_frame_for_sheet(fx: float, fy: float, sheet_code: str, sheet_title: str) -> None:
        if use_std_titleblock and tb_block_name:
            _place_standard_titleblock(
                msp=msp,
                tb_block_name=tb_block_name,
                x_off=fx,
                y_off=fy,
                scale=tb_scale,
                sheet_code=sheet_code,
                sheet_title=sheet_title,
                brand_title=brand_title,
                project_name=project_name,
                subtitle=subtitle,
                layer_frame="KHUNG_TEN",
                text_layer=text_layer,
            )
        else:
            _draw_sheet_frame(
                msp, fx, fy, frame_w, frame_h, sheet_code, sheet_title, brand_title, project_name, subtitle
            )

    def note_box_width(fx: float, note_x: float) -> float:
        if use_std_titleblock:
            return max(1600.0, (fx + 348.0 * tb_scale) - note_x)
        return max(2200.0, (fx + frame_w - 400.0) - note_x)

    tables = [it for it in data.items if it.role in ("TABLE_4", "TABLE_2", "TABLE_6")]
    counters = [it for it in data.items if it.role in ("SERVE_COUNTER", "PHO_COUNTER", "COMBINED_KITCHEN_COUNTER")]
    kitchens = [it for it in data.items if it.role in ("BACK_KITCHEN", "COMBINED_KITCHEN_COUNTER", "GAS_STOVE", "BONE_POT")]
    dishwashes = [it for it in data.items if it.role in ("DISHWASH_ZONE", "DISHWASHER_POSEIDON", "DISHWASHER_ULTRA18", "FLOOR_WASH_AREA")]
    logo_walls = [it for it in data.items if it.role == "LOGO_WALL"]
    drink_fridges = [it for it in data.items if it.role == "DRINK_FRIDGE"]
    than_tais = [it for it in data.items if it.role == "THAN_TAI"]
    cashiers = [it for it in data.items if it.role == "CASHIER"]
    wcs = [it for it in data.items if it.role == "WC_ZONE"]
    total_seats = sum(it.seats for it in tables)
    entrance_cx = _compute_entrance_center_x(data)
    dim_override = {"dimtxt": 160.0, "dimasz": 100.0, "dimexe": 80.0, "dimexo": 60.0}

    # =========================================================================
    # SHEET 1: MB-01 — MẶT BẰNG BỐ TRÍ NỘI THẤT & KÍCH THƯỚC
    # =========================================================================
    fx, fy, dx, dy = sheet_origin(0)
    draw_frame_for_sheet(fx, fy, "MB-01", "MẶT BẰNG BỐ TRÍ NỘI THẤT & KÍCH THƯỚC")
    _draw_base_architecture(msp, data, dx, dy, wall_layer, entrance_center_x=entrance_cx)
    for it in data.items:
        if it.block_name in doc.blocks:
            msp.add_blockref(
                it.block_name,
                (round(it.x + dx, 1), round(it.y + dy, 1)),
                dxfattribs={"layer": furn_layer, "rotation": it.rotation_deg},
            )
    # Overall Dimensions on MB-01
    dw = msp.add_linear_dim(
        base=(site_min_x + dx, site_min_y + dy - 700.0),
        p1=(site_min_x + dx, site_min_y + dy),
        p2=(site_max_x + dx, site_min_y + dy),
        dxfattribs={"layer": dim_layer},
    )
    dw.render()
    dh = msp.add_linear_dim(
        base=(site_min_x + dx - 700.0, site_min_y + dy),
        p1=(site_min_x + dx, site_min_y + dy),
        p2=(site_min_x + dx, site_max_y + dy),
        angle=90,
        dxfattribs={"layer": dim_layer},
    )
    dh.render()
    note_x_mb01 = site_max_x + dx + 450.0
    msp.add_mtext(
        f"TỔNG SỐ CHỖ NGỒI: {total_seats} GHẾ\\PKIỂU BẾP–QUẦY: {data.kitchen_mode}",
        dxfattribs={
            "layer": text_layer,
            "char_height": 200.0,
            "width": note_box_width(fx, note_x_mb01),
            "insert": (note_x_mb01, site_max_y + dy),
        },
    )

    # =========================================================================
    # SHEET 2: MB-02 — MẶT BẰNG XÂY TƯỜNG, VÁCH NGĂN & ĐỊNH VỊ QUẦY
    # =========================================================================
    fx, fy, dx, dy = sheet_origin(1)
    draw_frame_for_sheet(fx, fy, "MB-02", "MẶT BẰNG XÂY TƯỜNG, VÁCH NGĂN & ĐỊNH VỊ QUẦY")
    _draw_base_architecture(msp, data, dx, dy, wall_layer, entrance_center_x=entrance_cx)
    # New walls & partitions with Hatch
    wall_len_m = 0.0
    for pts in data.new_walls:
        shifted = [(x + dx, y + dy) for x, y in pts]
        msp.add_lwpolyline(shifted, close=(len(shifted) >= 3), dxfattribs={"layer": "WALL_NEW"})
        for i in range(len(pts) - 1):
            wall_len_m += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) / 1000.0
        if len(shifted) >= 3:
            hatch = msp.add_hatch(color=252, dxfattribs={"layer": "HATCH"})
            hatch.set_pattern_fill("ANSI31", scale=10.0)
            hatch.paths.add_polyline_path(shifted, is_closed=True)

    partition_len_m = 0.0
    for pts in data.new_partitions:
        shifted = [(x + dx, y + dy) for x, y in pts]
        msp.add_lwpolyline(shifted, close=(len(shifted) >= 3), dxfattribs={"layer": "PARTITION_NEW"})
        for i in range(len(pts) - 1):
            partition_len_m += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) / 1000.0

    # Counter / Kitchen / WC / Dishwash positioning frames + positioning Dimensions + Brand Logo Wall
    counter_linear_m = 0.0
    for it in counters + [k for k in kitchens if k not in counters] + dishwashes + cashiers + wcs + logo_walls:
        if it.block_name in doc.blocks:
            msp.add_blockref(
                it.block_name,
                (round(it.x + dx, 1), round(it.y + dy, 1)),
                dxfattribs={"layer": "WALL_NEW", "rotation": it.rotation_deg},
            )
        if it.role in ("PHO_COUNTER", "COMBINED_KITCHEN_COUNTER", "CASHIER"):
            counter_linear_m += max(it.w_mm, it.d_mm) / 1000.0
        # Add positioning dimension (width) for key architectural zones on MB-02
        if it.role in ("PHO_COUNTER", "COMBINED_KITCHEN_COUNTER", "BACK_KITCHEN", "WC_ZONE", "DISHWASH_ZONE") and it.w_mm > 300:
            x1 = it.cx - it.w_mm / 2.0 + dx
            x2 = it.cx + it.w_mm / 2.0 + dx
            y_ref = it.cy - it.d_mm / 2.0 + dy
            d_pos = msp.add_linear_dim(
                base=(x1, y_ref - 280.0),
                p1=(x1, y_ref),
                p2=(x2, y_ref),
                override=dim_override,
                dxfattribs={"layer": dim_layer},
            )
            d_pos.render()

    # Brand Logo Wall callout on MB-02
    note_x_mb02 = site_max_x + dx + 450.0
    msp.add_mtext(
        f"VÁCH LOGO THƯƠNG HIỆU: {logo_wall_text}\\P(Ốp gỗ/decal chuẩn nhận diện)",
        dxfattribs={
            "layer": text_layer,
            "char_height": 190.0,
            "width": note_box_width(fx, note_x_mb02),
            "insert": (note_x_mb02, site_max_y + dy),
        },
    )

    # =========================================================================
    # SHEET 3: MB-03 — MẶT BẰNG ĐIỆN – NƯỚC (MEP)
    # =========================================================================
    fx, fy, dx, dy = sheet_origin(2)
    mb03_dx, mb03_dy = dx, dy
    draw_frame_for_sheet(fx, fy, "MB-03", "MẶT BẰNG ĐIỆN – NƯỚC (MEP)")
    _draw_base_architecture(msp, data, dx, dy, wall_layer, entrance_center_x=entrance_cx)

    # 3-phase power (Chan/Chần 3P-32A, Xương 3P-40A, Tủ tổng bếp 3P-60A) + plumbing + grease trap
    has_grease_trap = False
    if counters or kitchens:
        panel_anchor = (kitchens or counters)[0]
        msp.add_blockref(
            sym_panel_60a,
            (panel_anchor.cx + dx - panel_anchor.w_mm * 0.35, panel_anchor.cy + dy - panel_anchor.d_mm * 0.35),
            dxfattribs={"layer": mep_elec_layer},
        )
        mep_counts["MEP_PANEL_60A"] += 1

    for cnt in counters:
        # 2x 3P-32A for Nồi Chan & Nồi Chần at serving counter
        msp.add_blockref(sym_3phase_32a, (cnt.cx + dx - 220, cnt.cy + dy), dxfattribs={"layer": mep_elec_layer})
        msp.add_blockref(sym_3phase_32a, (cnt.cx + dx + 220, cnt.cy + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["MEP_3PHASE_32A"] += 2
        if cnt.role == "COMBINED_KITCHEN_COUNTER":
            # Additional 3P-40A for Nồi Xương inside combined kitchen-counter
            msp.add_blockref(sym_3phase_40a, (cnt.cx + dx, cnt.cy + dy - 260), dxfattribs={"layer": mep_elec_layer})
            mep_counts["MEP_3PHASE_40A"] += 1
        # Water supply + floor drain + grease trap
        msp.add_blockref(sym_faucet, (cnt.cx + dx - 300, cnt.cy + dy + 220), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["FAUCET_SINK"] += 1
        msp.add_blockref(sym_drain, (cnt.cx + dx + 300, cnt.cy + dy + 220), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["FLOOR_DRAIN"] += 1
        msp.add_blockref(sym_grease, (cnt.cx + dx + 500, cnt.cy + dy - 300), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["GREASE_TRAP"] += 1
        has_grease_trap = True
        # Suggested drainage line toward rear corner
        msp.add_lwpolyline(
            [(cnt.cx + dx + 500, cnt.cy + dy - 300), (site_min_x + dx + 400, site_max_y + dy - 400)],
            dxfattribs={"layer": mep_plumb_layer},
        )

    for kit in kitchens:
        if kit not in counters and kit.role in ("BONE_POT", "BACK_KITCHEN"):
            # Dedicated 3P-40A for Nồi Xương + water supply (H=+1500mm) + floor drain
            msp.add_blockref(sym_3phase_40a, (kit.cx + dx, kit.cy + dy), dxfattribs={"layer": mep_elec_layer})
            mep_counts["MEP_3PHASE_40A"] += 1
            msp.add_blockref(sym_faucet, (kit.cx + dx - 300, kit.cy + dy), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["FAUCET_SINK"] += 1
            msp.add_blockref(sym_drain, (kit.cx + dx + 300, kit.cy + dy), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["FLOOR_DRAIN"] += 1
        elif kit.role == "BACK_KITCHEN":
            # Dedicated outlets for legacy BACK_KITCHEN
            msp.add_blockref(sym_outlet, (kit.cx + dx - 250, kit.cy + dy + 250), dxfattribs={"layer": mep_elec_layer})
            msp.add_blockref(sym_outlet, (kit.cx + dx + 250, kit.cy + dy + 250), dxfattribs={"layer": mep_elec_layer})
            mep_counts["OUTLET"] += 2

    # Dedicated MEP for Khu Rửa Bát (DISHWASH_ZONE: PA1 FLOOR_WASH / PA2 ULTRA18 + Tủ sấy 1m2 / PA3 POSEIDON)
    for dw in dishwashes:
        bn_up = dw.block_name.upper()
        is_poseidon = "POSEIDON" in bn_up
        is_ultra18 = ("ULTRA18" in bn_up) or ("M18" in bn_up)
        if is_poseidon:
            # PA3 POSEIDON (650x700xH1800): 1 cấp nước + 1 thoát sàn + 1 nguồn CB riêng (AT 3P-32A / 1P-32A)
            msp.add_blockref(sym_faucet, (dw.cx + dx - 220, dw.cy + dy), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["FAUCET_SINK"] += 1
            msp.add_blockref(sym_drain, (dw.cx + dx + 220, dw.cy + dy), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["FLOOR_DRAIN"] += 1
            msp.add_blockref(sym_3phase_32a, (dw.cx + dx, dw.cy + dy + 180), dxfattribs={"layer": mep_elec_layer})
            mep_counts["MEP_POSEIDON_CB"] += 1
            msp.add_mtext(
                "NGUỒN MÁY POSEIDON\n(AT 3P-32A / 1P-32A riêng)",
                dxfattribs={"layer": mep_elec_layer, "char_height": 75.0, "insert": (dw.cx + dx + 140, dw.cy + dy + 240)},
            )
        elif is_ultra18:
            # PA2 Siêu âm 1m8 + Tủ sấy Newsun 1m2: 1 cấp nước + 1 thoát sàn + 2 nguồn riêng (1P-20A/32A)
            msp.add_blockref(sym_faucet, (dw.cx + dx - 260, dw.cy + dy), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["FAUCET_SINK"] += 1
            msp.add_blockref(sym_drain, (dw.cx + dx + 260, dw.cy + dy), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["FLOOR_DRAIN"] += 1
            msp.add_blockref(sym_outlet, (dw.cx + dx - 180, dw.cy + dy + 200), dxfattribs={"layer": mep_elec_layer})
            msp.add_blockref(sym_outlet, (dw.cx + dx + 240, dw.cy + dy + 200), dxfattribs={"layer": mep_elec_layer})
            mep_counts["OUTLET"] += 2
            msp.add_mtext(
                "2 NGUỒN RIÊNG: MÁY SIÊU ÂM 1M8 + TỦ SẤY 1M2\n(1P-20A/32A)",
                dxfattribs={"layer": mep_elec_layer, "char_height": 72.0, "insert": (dw.cx + dx - 200, dw.cy + dy + 310)},
            )
        else:
            # PA1 Rửa bệt (1200-1500x600): 2 vòi cấp nước gắn tường + 1 thoát sàn (0 điện)
            msp.add_blockref(sym_faucet, (dw.cx + dx - 220, dw.cy + dy + 120), dxfattribs={"layer": mep_plumb_layer})
            msp.add_blockref(sym_faucet, (dw.cx + dx + 140, dw.cy + dy + 120), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["FAUCET_SINK"] += 2
            msp.add_blockref(sym_drain, (dw.cx + dx - 260, dw.cy + dy - 120), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["FLOOR_DRAIN"] += 1
        if not has_grease_trap:
            msp.add_blockref(sym_grease, (dw.cx + dx, dw.cy + dy - 220), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["GREASE_TRAP"] += 1
            has_grease_trap = True

    # Ensure drains & water supply for WC
    for wc in wcs:
        msp.add_blockref(sym_drain, (wc.cx + dx, wc.cy + dy), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["FLOOR_DRAIN"] += 1
        msp.add_blockref(sym_faucet, (wc.cx + dx - 250, wc.cy + dy), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["FAUCET_SINK"] += 1

    # Dedicated outlets at Cashier, Drink Fridge, and Bàn Thần Tài
    for cash in cashiers:
        msp.add_blockref(sym_outlet, (cash.cx + dx, cash.cy + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["OUTLET"] += 1
    for df in drink_fridges:
        msp.add_blockref(sym_outlet, (df.cx + dx, df.cy + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["OUTLET"] += 1
    for tt in than_tais:
        msp.add_blockref(sym_outlet, (tt.cx + dx, tt.cy + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["OUTLET"] += 1
    for lw in logo_walls:
        msp.add_blockref(sym_outlet, (lw.cx + dx, lw.cy + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["OUTLET"] += 1

    target_wall_outlets = max(4, round(total_seats / 5))
    y_step = max(2200.0, site_h / (target_wall_outlets / 2 + 1))
    cur_y = site_min_y + 1500.0
    while cur_y < site_max_y - 1000.0 and mep_counts["OUTLET"] < target_wall_outlets + 2:
        msp.add_blockref(sym_outlet, (site_min_x + dx + 120.0, cur_y + dy), dxfattribs={"layer": mep_elec_layer})
        msp.add_blockref(sym_outlet, (site_max_x + dx - 120.0, cur_y + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["OUTLET"] += 2
        cur_y += y_step

    # Mandatory MEP construction notes panel on MB-03
    mep_rules = standards.mep_rules
    notes_lines = [
        f"GHI CHÚ KỸ THUẬT ĐIỆN – NƯỚC CHUẨN ({brand_title}):",
        "1. Nồi Chan & Nồi Chần (Quầy ra đồ): mỗi nồi 1 AT 3P-32A riêng, dây 4x6 mm2, khoét mặt đá theo nồi thực tế.",
        "2. Cụm Bếp ga CN 2 họng + Nồi Xương đặt sát nhau dưới 1 Chụp hút mùi công nghiệp chung (cao độ >= 2000mm).",
        "3. Vòi cấp nước cao 1500mm riêng cho Nồi Xương; vòi xịt rửa sàn dài 8m tại khu bếp.",
        "4. Rãnh thoát sàn rộng 250 sâu 200 chạy dọc bếp ga – nồi xương – rửa bát, nối ống thoát chính qua Hệ thống bể tách mỡ.",
        f"5. Ổ cắm đôi khu khách, thu ngân, tủ đông, tủ mát: H=+{mep_rules.outlet_elevation_z_mm:.0f}mm.",
    ]
    note_x_mb03 = site_max_x + dx + 450.0
    msp.add_mtext(
        "\\P".join(notes_lines),
        dxfattribs={
            "layer": text_layer,
            "char_height": 150.0,
            "width": note_box_width(fx, note_x_mb03),
            "insert": (note_x_mb03, site_max_y + dy),
        },
    )

    # =========================================================================
    # SHEET 4: MB-04 — MẶT BẰNG TRẦN – ĐÈN – QUẠT & HÚT MÙI
    # =========================================================================
    fx, fy, dx, dy = sheet_origin(3)
    mb04_dx, mb04_dy = dx, dy
    draw_frame_for_sheet(fx, fy, "MB-04", "MẶT BẰNG TRẦN – ĐÈN – QUẠT & HÚT MÙI")
    _draw_base_architecture(msp, data, dx, dy, wall_layer, entrance_center_x=entrance_cx)

    # 1. Pendant light centered over EVERY dining table
    for tb in tables:
        msp.add_blockref(sym_pendant, (tb.cx + dx, tb.cy + dy), dxfattribs={"layer": ceil_layer})
        mep_counts["LIGHT_PENDANT"] += 1

    # 2. Downlight grid across site
    grid_step = max(1800.0, standards.mep_rules.downlight_grid_spacing_mm)
    gx = site_min_x + grid_step / 2.0
    while gx < site_max_x - 400.0:
        gy = site_min_y + grid_step / 2.0
        while gy < site_max_y - 400.0:
            msp.add_blockref(sym_downlight, (gx + dx, gy + dy), dxfattribs={"layer": ceil_layer})
            mep_counts["LIGHT_DOWNLIGHT"] += 1
            gy += grid_step
        gx += grid_step

    # 3. Wall fans evenly along dining walls (scaled to seat count)
    min_fans = max(2, round(total_seats / 10))
    fan_y_step = max(2400.0, site_h / (min_fans / 2 + 1))
    fy_pos = site_min_y + 1800.0
    while fy_pos < site_max_y - 1200.0 and mep_counts["FAN_WALL"] < min_fans + 2:
        msp.add_blockref(sym_fan, (site_min_x + dx + 180.0, fy_pos + dy), dxfattribs={"layer": ceil_layer})
        msp.add_blockref(sym_fan, (site_max_x + dx - 180.0, fy_pos + dy), dxfattribs={"layer": ceil_layer})
        mep_counts["FAN_WALL"] += 2
        fy_pos += fan_y_step

    # 4. Exhaust hood & suggested duct route (1 unified if COMBINED, 2 branches if SPLIT)
    for idx_h, anchor in enumerate(counters + [k for k in kitchens if k not in counters]):
        hw = max(anchor.w_mm * 0.7, 900.0) / 2.0
        hd = max(anchor.d_mm * 0.6, 700.0) / 2.0
        msp.add_lwpolyline(
            [
                (anchor.cx + dx - hw, anchor.cy + dy - hd),
                (anchor.cx + dx + hw, anchor.cy + dy - hd),
                (anchor.cx + dx + hw, anchor.cy + dy + hd),
                (anchor.cx + dx - hw, anchor.cy + dy + hd),
            ],
            close=True,
            dxfattribs={"layer": "HVAC_EXHAUST"},
        )
        # Suggested exhaust duct centerline to rear wall
        msp.add_lwpolyline(
            [(anchor.cx + dx, anchor.cy + dy), (anchor.cx + dx, site_max_y + dy - 200.0)],
            dxfattribs={"layer": "HVAC_EXHAUST"},
        )
        mep_counts["EXHAUST_HOOD"] += 1

    # =========================================================================
    # AUTO-PATCH (REAL DXF + BOQ INSERTION) BEFORE SAVING DXF & AUDITING
    # =========================================================================
    applied_patches: List[str] = []

    # Auto-Patch 1: Ensure minimum wall fans on MB-04 match seat scale
    required_min_fans = max(2, round(total_seats / 10))
    if mep_counts["FAN_WALL"] < required_min_fans:
        missing_fans = required_min_fans - mep_counts["FAN_WALL"]
        y_span = max(800.0, site_h - 1600.0)
        for idx_f in range(missing_fans):
            frac = (idx_f + 1) / (missing_fans + 1)
            py = site_min_y + 800.0 + frac * y_span
            px = (site_min_x + 180.0) if (idx_f % 2 == 0) else (site_max_x - 180.0)
            msp.add_blockref(sym_fan, (px + mb04_dx, py + mb04_dy), dxfattribs={"layer": ceil_layer})
        mep_counts["FAN_WALL"] += missing_fans
        applied_patches.append(
            f"Auto-Patch MB-04: Đã chèn bổ sung {missing_fans} quạt ({sym_fan}) đạt tối thiểu {required_min_fans} cái cho {total_seats} ghế."
        )

    # Auto-Patch 2: Ensure Grease Trap on MB-03 whenever counter/kitchen/dishwash exists
    if (counters or kitchens or dishwashes) and mep_counts["GREASE_TRAP"] == 0:
        gx_trap = site_min_x + 450.0 + mb03_dx
        gy_trap = site_max_y - 450.0 + mb03_dy
        msp.add_blockref(sym_grease, (gx_trap, gy_trap), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["GREASE_TRAP"] += 1
        has_grease_trap = True
        applied_patches.append(
            f"Auto-Patch MB-03: Đã chèn bổ sung 1 Hố ga tách mỡ ({sym_grease}) tại góc thoát nước cuối nhà."
        )

    # Save combined 4-sheet DXF
    safe_proj = re.sub(r"[^A-Za-z0-9_\-]+", "_", project_name).strip("_") or "project"
    prefix = standards.brand_overrides.file_prefix
    out_dxf = output_dir / f"{prefix}_{safe_proj}_MB01_MB04.dxf"
    doc.saveas(str(out_dxf))

    # Render PNG preview of MB-01..MB-04 alongside DXF (safe fallback on error)
    out_preview_png = output_dir / f"{prefix}_{safe_proj}_MB01_MB04_preview.png"
    _render_dxf_preview_png(out_dxf, out_preview_png, dpi=160)

    # Export 4-page A3 PDF (MB-01..MB-04) via AutoCAD accoreconsole.exe with PdfPages fallback
    sheet_windows = [
        (idx * sheet_pitch_x, 0.0, idx * sheet_pitch_x + frame_w, frame_h)
        for idx in range(4)
    ]
    out_pdf = output_dir / f"{prefix}_{safe_proj}_MB01_MB04.pdf"
    plot_dxf_sheets_to_pdf(out_dxf, out_pdf, sheet_windows)

    # Phase 3 Reference Benchmark Audit
    ref_dir = reference_brand_dir or (Path(__file__).resolve().parent.parent / "brands" / (standards.base_brand_id or standards.brand_id))
    scorecard = audit_tech_drawing_against_references(
        total_seats=total_seats,
        kitchen_mode=data.kitchen_mode,
        mep_counts=dict(mep_counts),
        has_grease_trap=has_grease_trap or (len(counters) == 0 and len(kitchens) == 0 and len(dishwashes) == 0),
        has_mandatory_notes=True,
        brand_dir=ref_dir,
        applied_patches=applied_patches,
    )

    # Build exact 100%-matching BOQ rows
    role_counts = Counter(it.role for it in data.items)
    dw_names = " ".join(dw.block_name.upper() for dw in dishwashes)
    dishwash_is_poseidon = "POSEIDON" in dw_names or role_counts.get("DISHWASHER_POSEIDON", 0) > 0
    dishwash_is_ultra18 = ("ULTRA18" in dw_names) or ("M18" in dw_names) or role_counts.get("DISHWASHER_ULTRA18", 0) > 0
    dw_qty = (
        role_counts.get("DISHWASH_ZONE", 0)
        + role_counts.get("DISHWASHER_POSEIDON", 0)
        + role_counts.get("DISHWASHER_ULTRA18", 0)
        + role_counts.get("FLOOR_WASH_AREA", 0)
    )
    dish_rack_qty = role_counts.get("DISH_RACK", 0) or role_counts.get("DISHWASH_ZONE", 0)
    if dishwash_is_poseidon:
        dw_boq_name = "Máy rửa bát công nghiệp POSEIDON (rửa nhanh có sấy)"
        dw_boq_spec = "650x700xH1800 mm (AT 2P-40A dây 3x6 mm2)"
    elif dishwash_is_ultra18:
        dw_boq_name = "Máy rửa bát siêu âm 2 bồn 1m8 + Tủ sấy bát Newsun 1m2"
        dw_boq_spec = "Máy 1800x800 + Tủ sấy 1270x600 (2 nguồn 1P-20A/32A)"
    else:
        dw_boq_name = "Khu Rửa bệt (2 vòi cấp nước + thoát sàn)"
        dw_boq_spec = "(1200-1500)x600 mm (0 điện, nối bể tách mỡ)"
    boq_items: List[Dict[str, Any]] = [
        {"category": "Nội thất", "name": "Bàn ăn 4 chỗ (kèm ghế)", "spec": standards.blocks_catalog.get("TABLE_4").block_name if "TABLE_4" in standards.blocks_catalog else "TABLE_4", "unit": "Bộ", "qty": role_counts.get("TABLE_4", 0), "note": "Khớp 100% MB-01"},
        {"category": "Nội thất", "name": "Bàn ăn 2 chỗ (kèm ghế)", "spec": standards.blocks_catalog.get("TABLE_2").block_name if "TABLE_2" in standards.blocks_catalog else "TABLE_2", "unit": "Bộ", "qty": role_counts.get("TABLE_2", 0), "note": "Khớp 100% MB-01"},
        {"category": "Nội thất", "name": "Tổng số chỗ ngồi", "spec": "KPI mặt bằng", "unit": "Ghế", "qty": total_seats, "note": data.kitchen_mode},
        {"category": "Nội thất", "name": "Bàn Thu Ngân", "spec": "1000x700 mm (gần lối vào)", "unit": "Bộ", "qty": role_counts.get("CASHIER", 0), "note": "MB-01"},
        {"category": "Nội thất", "name": "Tủ Mát Bán Nước (khu khách)", "spec": "700x650 mm (tách tủ bếp)", "unit": "Chiếc", "qty": role_counts.get("DRINK_FRIDGE", 0), "note": "MB-01"},
        {"category": "Nội thất", "name": "Bàn Thần Tài góc cửa", "spec": "500x500 mm", "unit": "Bộ", "qty": role_counts.get("THAN_TAI", 0), "note": "MB-01"},
        {"category": "Thiết bị Bếp & Rửa", "name": dw_boq_name, "spec": dw_boq_spec, "unit": "Khu", "qty": dw_qty, "note": "KT-01 / KT-02"},
        {"category": "Thiết bị Bếp & Rửa", "name": "Kệ úp bát inox (gần khu rửa bát)", "spec": "1500x600xH1700 mm (4 tầng)", "unit": "Chiếc", "qty": dish_rack_qty, "note": "Dùng chung cả 3 PA rửa bát"},
        {"category": "Xây dựng & Quầy", "name": "Chiều dài hệ Quầy / Bếp", "spec": data.kitchen_mode, "unit": "md", "qty": round(counter_linear_m, 2), "note": "Đo trực tiếp từ MB-02"},
        {"category": "Xây dựng & Quầy", "name": "Vách Logo thương hiệu (gỗ nan + bảng hộp đèn)", "spec": standards.brand_overrides.logo_wall_text, "unit": "Bộ", "qty": role_counts.get("LOGO_WALL", 0), "note": "MB-02 (đối diện lối đi vào)"},
        {"category": "Xây dựng & Quầy", "name": "Vách kính & Biển Menu mặt Quầy Bếp", "spec": f"Khung thép đen + Alu cam + Biển Menu {standards.brand_overrides.title_block_brand_text}", "unit": "Hệ", "qty": len(counters), "note": "MB-02 (theo chuẩn 3D)"},
        {"category": "Xây dựng & Quầy", "name": "Khu WC (Bồn cầu + Lavabo)", "spec": "Tường 110 + cửa 700 + TBVS", "unit": "Phòng", "qty": role_counts.get("WC_ZONE", 0), "note": "MB-01 / MB-02"},
        {"category": "Xây dựng & Quầy", "name": "Tường xây mới (WALL_NEW)", "spec": "Gạch / vách xây", "unit": "md", "qty": round(wall_len_m, 2), "note": "MB-02"},
        {"category": "Xây dựng & Quầy", "name": "Vách ngăn (PARTITION_NEW)", "spec": "Thạch cao / kính", "unit": "md", "qty": round(partition_len_m, 2), "note": "MB-02"},
        {"category": "Điện (MEP)", "name": "Tủ điện tổng khu Bếp", "spec": "AT 3P-60A, dây 4x10 mm2", "unit": "Tủ", "qty": mep_counts.get("MEP_PANEL_60A", 0), "note": "MB-03"},
        {"category": "Điện (MEP)", "name": "Điểm nguồn 3 pha Nồi Chan / Nồi Chần", "spec": "AT 3P-32A riêng/nồi, dây 4x6 mm2", "unit": "Điểm", "qty": mep_counts.get("MEP_3PHASE_32A", 0), "note": "MB-03"},
        {"category": "Điện (MEP)", "name": "Điểm nguồn 3 pha Nồi Xương", "spec": "AT 3P-40A, dây 4x8 mm2", "unit": "Điểm", "qty": mep_counts.get("MEP_3PHASE_40A", 0), "note": "MB-03"},
        {"category": "Điện (MEP)", "name": "Điểm nguồn CB riêng Máy rửa bát POSEIDON", "spec": "AT 3P-32A hoặc 1P-32A tùy model", "unit": "Điểm", "qty": mep_counts.get("MEP_POSEIDON_CB", 0), "note": "MB-03 (PA3 POSEIDON)"},
        {"category": "Điện (MEP)", "name": "Ổ cắm đôi thiết bị & khu khách", "spec": sym_outlet, "unit": "Bộ", "qty": mep_counts.get("OUTLET", 0), "note": "MB-03 (H=+400mm)"},
        {"category": "Nước (MEP)", "name": "Đầu cấp nước thiết bị / vòi", "spec": sym_faucet, "unit": "Điểm", "qty": mep_counts.get("FAUCET_SINK", 0), "note": "MB-03 (Nồi xương H=+1500mm)"},
        {"category": "Nước (MEP)", "name": "Phễu thoát sàn", "spec": sym_drain, "unit": "Bộ", "qty": mep_counts.get("FLOOR_DRAIN", 0), "note": "MB-03"},
        {"category": "Nước (MEP)", "name": "Hố ga tách mỡ (Grease Trap)", "spec": "Inox 304 (nối rãnh 250x200)", "unit": "Bộ", "qty": mep_counts.get("GREASE_TRAP", 0), "note": "MB-03"},
        {"category": "Trần – Đèn – HVAC", "name": "Đèn thả tâm bàn ăn", "spec": sym_pendant, "unit": "Bộ", "qty": mep_counts.get("LIGHT_PENDANT", 0), "note": "1 bộ / bàn (MB-04)"},
        {"category": "Trần – Đèn – HVAC", "name": "Đèn lon / Downlight", "spec": sym_downlight, "unit": "Bộ", "qty": mep_counts.get("LIGHT_DOWNLIGHT", 0), "note": "Lưới trần MB-04"},
        {"category": "Trần – Đèn – HVAC", "name": "Quạt treo tường / trần", "spec": sym_fan, "unit": "Cái", "qty": mep_counts.get("FAN_WALL", 0), "note": "MB-04"},
        {"category": "Trần – Đèn – HVAC", "name": "Chụp hút mùi bếp/quầy", "spec": "Inox + quạt ly tâm 400W (H>=2000mm)", "unit": "Hệ", "qty": mep_counts.get("EXHAUST_HOOD", 0), "note": "MB-04"},
    ]
    boq_items = [row for row in boq_items if row["qty"] > 0 or row["category"] == "Nội thất"]

    out_xlsx = output_dir / f"{prefix}_{safe_proj}_BOQ.xlsx"
    export_boq_xlsx(
        boq_items=boq_items,
        brand_title=brand_title,
        project_name=project_name,
        output_xlsx=out_xlsx,
        warnings=data.warnings,
        scorecard=scorecard,
    )

    result = TechDrawingSet(
        brand_id=standards.brand_id,
        brand_name=standards.brand_name,
        output_dxf_path=str(out_dxf),
        boq_xlsx_path=str(out_xlsx),
        sheets=["MB-01", "MB-02", "MB-03", "MB-04"],
        warnings=data.warnings,
    )
    return result, scorecard
