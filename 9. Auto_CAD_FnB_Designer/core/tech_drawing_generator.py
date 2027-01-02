"""Stage 3 (v2.0): Technical Drawing Auto-Deployer — Full 10-Sheet T.K.B.V.T.C (KT-01..KT-10) + BOQ.xlsx.

Reads back the architect-approved `layout_chot.dxf` (respecting unexploded Atomic Equipment Blocks),
applies active BrandStandards/BrandOverrides (e.g., Phở Lý Quốc Sư or Phở Bát Đàn),
generates 10 sheets side-by-side in Model Space + 10-page A3 PDF:
  KT-01: MẶT BẰNG CÔNG NĂNG
  KT-02: MẶT BẰNG XÂY TƯỜNG, VÁCH NGĂN & ĐỊNH VỊ QUẦY
  KT-03: MẶT BẰNG CẤP THOÁT NƯỚC (tách riêng, rãnh 250x200 có dim, Leader kéo ra ngoài)
  KT-04: CHI TIẾT MÁNG THOÁT NƯỚC (3 hình chiếu)
  KT-05: MẶT BẰNG THIẾT BỊ (Trần – Đèn – Quạt – Hút mùi, Leader kéo ra ngoài)
  KT-06: MẶT BẰNG ĐIỆN Ổ CẮM (tách riêng, Tủ điện tổng tự tính theo phụ tải thực, Leader kéo ra ngoài)
  KT-07: MẶT CHÍNH QUẦY RA ĐỒ (Parametric theo chiều dài quầy trên MB)
  KT-08: BÀN RA ĐỒ (Parametric + khoét đá 2 nồi phở)
  KT-09: BÀN CHẶT XƯƠNG, BÀN SƠ CHẾ (Parametric)
  KT-10: KỆ BÁT (Parametric)
"""

from __future__ import annotations

import datetime as _dt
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
from core.detail_sheets_generator import (
    draw_detail_cashier_desk,
    draw_detail_chopping_prep_table,
    draw_detail_counter_front,
    draw_detail_counter_side,
    draw_detail_dish_rack,
    draw_detail_drain_trench,
    draw_detail_serve_table,
)
from core.dxf_exporter import DOOR_LIBRARY_BLOCK_NAMES, draw_architectural_shell
from core.dxf_ingestor import classify_block_role
from core.electrical_calc import calculate_kitchen_electrical_load
from core.reference_auditor import BenchmarkScorecard, audit_tech_drawing_against_references
from core.schemas import BrandStandards, TechDrawingSet
from core.site_parser import read_dxf_lenient

SHEET_CODES_V2 = [
    "KT-01",
    "KT-02",
    "KT-03",
    "KT-04",
    "KT-05",
    "KT-06",
    "KT-07",
    "KT-08",
    "KT-09",
    "KT-10",
    "KT-11",
    "KT-12",
]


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
    """Match block name against standards.blocks_catalog or Atomic Equipment Block prefixes."""
    for role, bspec in standards.blocks_catalog.items():
        if bspec.block_name == block_name:
            if role.startswith(("DOOR_", "GLASS_WALL")):
                return "ARCH_DOOR_GLASS"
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

            if role == "ARCH_DOOR_GLASS":
                continue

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
        xs = [it.cx for it in items] or [0.0, 6000.0]
        ys = [it.cy for it in items] or [0.0, 12000.0]
        boundary_pts = [
            (min(xs) - 1000, min(ys) - 1000),
            (max(xs) + 1000, min(ys) - 1000),
            (max(xs) + 1000, max(ys) + 1000),
            (min(xs) - 1000, max(ys) + 1000),
        ]
    else:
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
    if label:
        blk.add_mtext(
            label,
            dxfattribs={
                "layer": "TEXT",
                "char_height": max(65.0, radius * 0.62),
                "attachment_point": 4,
                "insert": (radius + 50.0, 0),
            },
        )
    return name


def _add_external_leader(
    msp,
    target_pt: Tuple[float, float],
    outside_pt: Tuple[float, float],
    shelf_end_pt: Tuple[float, float],
    text: str,
    char_h: float = 135.0,
    layer: str = "DIM",
    text_layer: str = "TEXT",
    align_right: bool = False,
) -> None:
    """Pull a technical MEP callout cleanly OUTSIDE the exterior wall via a 2-segment Leader."""
    msp.add_lwpolyline([target_pt, outside_pt, shelf_end_pt], dxfattribs={"layer": layer})
    msp.add_circle(target_pt, radius=55.0, dxfattribs={"layer": layer})
    att = 6 if align_right else 4
    tx = shelf_end_pt[0] - 80.0 if align_right else shelf_end_pt[0] + 80.0
    msp.add_mtext(
        text.replace("\n", "\\P"),
        dxfattribs={
            "layer": text_layer,
            "char_height": char_h,
            "attachment_point": att,
            "insert": (tx, shelf_end_pt[1]),
        },
    )


STANDARD_PRINT_SCALES = (50, 75, 100, 125, 150, 200)
TITLEBLOCK_PAPER_W = 420.26
TITLEBLOCK_PAPER_H = 297.19


def _compute_titleblock_scale(site_w: float, site_h: float) -> float:
    """Choose standard architectural print scale so site + external MEP leaders fit inside A3 clean zone."""
    for s in STANDARD_PRINT_SCALES:
        if (site_w + 5200.0) <= 340.0 * s and (site_h + 3600.0) <= 270.0 * s:
            return float(s)
    req = max((site_w + 5200.0) / 340.0, (site_h + 3600.0) / 270.0)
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
    designer_name: str = "KTS. NGUYỄN VŨ SƠN",
    issue_date: str = "",
    layer_frame: str = "KHUNG_TEN",
    text_layer: str = "TEXT",
) -> None:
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
    date_str = issue_date or _dt.date.today().strftime("%d/%m/%Y")
    msp.add_mtext(
        f"{sheet_title}\\P{brand_title}\\P{subtitle}\\P"
        f"CÔNG TRÌNH: {project_name.upper()}\\P"
        f"CHỦ TRÌ: {designer_name} | NGÀY: {date_str}\\P"
        f"KÝ HIỆU: {sheet_code} | TỶ LỆ: 1:{int(scale)}",
        dxfattribs={
            "layer": text_layer,
            "char_height": round(1.65 * scale, 1),
            "width": round(51.0 * scale, 1),
            "insert": (round(x_off + 365.0 * scale, 1), round(y_off + 58.0 * scale, 1)),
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
    designer_name: str = "KTS. NGUYỄN VŨ SƠN",
    issue_date: str = "",
    layer_frame: str = "KHUNG_TEN",
) -> None:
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
    tb_h = 1800.0
    msp.add_line((x_off, y_off + tb_h), (x_off + frame_w, y_off + tb_h), dxfattribs={"layer": layer_frame})
    d1 = x_off + frame_w * 0.35
    d2 = x_off + frame_w * 0.80
    msp.add_line((d1, y_off), (d1, y_off + tb_h), dxfattribs={"layer": layer_frame})
    msp.add_line((d2, y_off), (d2, y_off + tb_h), dxfattribs={"layer": layer_frame})

    date_str = issue_date or _dt.date.today().strftime("%d/%m/%Y")
    msp.add_mtext(
        f"{brand_title}\\P{subtitle}",
        dxfattribs={"layer": "TEXT", "char_height": 250.0, "insert": (x_off + 250.0, y_off + tb_h - 300.0)},
    )
    msp.add_mtext(
        f"{sheet_title}\\PCÔNG TRÌNH: {project_name.upper()} | {designer_name} ({date_str})",
        dxfattribs={"layer": "TEXT", "char_height": 230.0, "insert": (d1 + 250.0, y_off + tb_h - 300.0)},
    )
    msp.add_mtext(
        f"KÝ HIỆU: {sheet_code}\\PTỶ LỆ: 1:50",
        dxfattribs={"layer": "TEXT", "char_height": 270.0, "insert": (d2 + 250.0, y_off + tb_h - 300.0)},
    )


def _compute_entrance_center_x(data: ApprovedLayoutData) -> float:
    bxs = [p[0] for p in data.boundary_pts]
    bys = [p[1] for p in data.boundary_pts]
    min_x, max_x = min(bxs), max(bxs)
    min_y = min(bys)
    entrance_cx = 0.5 * (min_x + max_x)
    front_blocks = [
        it for it in data.items
        if it.role in ("SERVE_COUNTER", "PHO_COUNTER", "CASHIER", "COMBINED_KITCHEN_COUNTER")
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


def _render_dxf_preview_png(dxf_path: Path, png_path: Path, dpi: int = 160) -> Optional[Path]:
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
    designer_name: str = "KTS. NGUYỄN VŨ SƠN",
    issue_date: Optional[str] = None,
    ceiling_height_mm: float = 3100.0,
    preserve_original_base: bool = False,
    overrides: Optional[Dict[str, float]] = None,
) -> Tuple[TechDrawingSet, BenchmarkScorecard]:
    """Generate 1 combined Model Space DXF (KT-01..KT-12) + 12-page A3 PDF + BOQ.xlsx + Scorecard.

    When `preserve_original_base=True` (architect-drawn .dwg/.dxf floorplan), preserves 100% of the
    original CAD geometry intact on KT-01 and uses a light-grey dimmed clone as the base for
    KT-02, KT-03, KT-05, KT-06 so slanted walls, custom columns, hatches, and doors are never lost.
    """
    approved_layout_dxf = Path(approved_layout_dxf).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    data = read_approved_layout_dxf(approved_layout_dxf, standards)
    src_layout_doc, _ = read_dxf_lenient(approved_layout_dxf)

    # When preserving an architect's freehand floorplan, also merge hybrid Vietnamese text+box detections
    if preserve_original_base:
        from core.floorplan_inspector import detect_items_hybrid

        hybrid_items, hybrid_warns, _ = detect_items_hybrid(src_layout_doc, standards)
        if hybrid_items:
            data.items = hybrid_items
            data.warnings = hybrid_warns
        try:
            ext_src = ezdxf_bbox.extents(src_layout_doc.modelspace(), fast=True)
            if ext_src.has_data:
                data.boundary_pts = [
                    (float(ext_src.extmin.x), float(ext_src.extmin.y)),
                    (float(ext_src.extmax.x), float(ext_src.extmin.y)),
                    (float(ext_src.extmax.x), float(ext_src.extmax.y)),
                    (float(ext_src.extmin.x), float(ext_src.extmax.y)),
                ]
        except Exception:
            pass

    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # mm
    if "Standard" in doc.styles:
        doc.styles.get("Standard").dxf.font = "arial.ttf"

    wall_layer = standards.layers.get("wall_existing", "Tuong")
    furn_layer = standards.layers.get("furniture", "NOITHAT")
    dim_layer = standards.layers.get("dim", "DIM")
    text_layer = standards.layers.get("text_note", "TEXT")
    door_layer = standards.layers.get("door", "AP_CUA")
    mep_elec_layer = standards.layers.get("mep_electric", "MEP_ELECTRIC")
    mep_plumb_layer = standards.layers.get("mep_plumbing", "MEP_PLUMBING")
    ceil_layer = standards.layers.get("ceiling_lighting", "CEILING_LIGHTING")

    for lname, aci in [
        (wall_layer, 7),
        ("WALL_OUTER", 7),
        ("TH-Hatch 1", 252),
        ("WALL_NEW", 1),
        ("PARTITION_NEW", 4),
        (furn_layer, 30),
        ("BG_EQUIP", 9),
        (door_layer, 3),
        (dim_layer, 8),
        (text_layer, 7),
        (mep_elec_layer, 1),
        (mep_plumb_layer, 5),
        (ceil_layer, 2),
        ("HVAC_EXHAUST", 6),
        ("KHUNG_TEN", 7),
        ("HATCH", 252),
        ("SITE_OBSTACLE", 5),
    ]:
        if lname not in doc.layers:
            doc.layers.add(lname, color=aci)

    # Import blocks & optionally build 1:1 passthrough base blocks from architect's original floorplan
    has_passthrough_base = False
    if preserve_original_base:
        try:
            imp_all = Importer(src_layout_doc, doc)
            src_ents = [e for e in src_layout_doc.modelspace() if e.dxftype() not in ("VIEWPORT",)]
            if src_ents:
                orig_blk = doc.blocks.new(name="ARCHITECT_BASE_ORIG")
                imp_all.import_entities(src_ents, target_layout=orig_blk)
                dim_blk = doc.blocks.new(name="ARCHITECT_BASE_DIMMED")
                imp_all.import_entities(src_ents, target_layout=dim_blk)
                imp_all.finalize()
                for e in dim_blk:
                    try:
                        e.dxf.layer = "BG_EQUIP"
                        e.dxf.color = 9
                    except Exception:
                        pass
                has_passthrough_base = True
        except Exception:
            has_passthrough_base = False

    if not has_passthrough_base:
        used_layout_blocks = {it.block_name for it in data.items if it.block_name in src_layout_doc.blocks}
        if used_layout_blocks:
            imp_layout = Importer(src_layout_doc, doc)
            for bn in used_layout_blocks:
                try:
                    imp_layout.import_block(bn)
                except Exception:
                    pass
            imp_layout.finalize()

    # Import MEP / Lighting / Fan / Door / TitleBlock blocks from master_blocks.dxf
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
        for dname in DOOR_LIBRARY_BLOCK_NAMES:
            if dname in mb_doc.blocks and dname not in doc.blocks:
                to_import.append(dname)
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

    # Clean compact symbol blocks (labels are pulled outside via Leaders -> zero clutter!)
    sym_outlet = mep_block_map.get("OUTLET") or _ensure_symbol_block(doc, "SYM_OUTLET", 110.0, "", mep_elec_layer)
    sym_3phase_32a = _ensure_symbol_block(doc, "SYM_MEP_3P_32A", 140.0, "", mep_elec_layer)
    sym_3phase_40a = _ensure_symbol_block(doc, "SYM_MEP_3P_40A", 150.0, "", mep_elec_layer)
    sym_3phase_50a = _ensure_symbol_block(doc, "SYM_MEP_3P_50A", 160.0, "", mep_elec_layer)
    sym_2phase_40a = _ensure_symbol_block(doc, "SYM_MEP_2P_40A", 140.0, "", mep_elec_layer)
    sym_panel_main = _ensure_symbol_block(doc, "SYM_TD_BEP_MAIN", 190.0, "", mep_elec_layer)
    sym_drain = mep_block_map.get("FLOOR_DRAIN") or _ensure_symbol_block(doc, "SYM_FLOOR_DRAIN", 100.0, "", mep_plumb_layer)
    sym_faucet = mep_block_map.get("FAUCET_SINK") or _ensure_symbol_block(doc, "SYM_WATER_SUPPLY", 100.0, "", mep_plumb_layer)
    sym_grease = _ensure_symbol_block(doc, "SYM_GREASE_TRAP", 200.0, "BỂ TÁCH MỠ", mep_plumb_layer)
    sym_pendant = _ensure_symbol_block(doc, "SYM_LIGHT_PENDANT", 130.0, "", ceil_layer)
    sym_downlight = mep_block_map.get("LIGHT_DOWNLIGHT") or _ensure_symbol_block(doc, "SYM_DOWNLIGHT", 90.0, "", ceil_layer)
    sym_fan = mep_block_map.get("FAN_WALL") or _ensure_symbol_block(doc, "SYM_FAN_WALL", 160.0, "", ceil_layer)
    sym_fan_ceil = mep_block_map.get("FAN_CEILING") or _ensure_symbol_block(doc, "SYM_FAN_CEIL", 170.0, "", ceil_layer)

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
        frame_w = max(16500.0, site_w + 8000.0)
        frame_h = max(12000.0, site_h + 5600.0)
        sheet_pitch_x = frame_w + 2500.0

    brand_title = standards.brand_overrides.title_block_brand_text
    logo_wall_text = standards.brand_overrides.logo_wall_text
    subtitle = standards.brand_overrides.project_subtitle
    date_str = issue_date or _dt.date.today().strftime("%d/%m/%Y")

    msp = doc.modelspace()
    mep_counts: Counter[str] = Counter()

    def sheet_zone(idx: int) -> Tuple[float, float, float, float, float, float]:
        """Return (fx, fy, zone_x0, zone_y0, zone_w, zone_h) strictly inside clean drawing area above CHÚ THÍCH."""
        fx = idx * sheet_pitch_x
        fy = 0.0
        if use_std_titleblock:
            # CHÚ THÍCH horizontal line is at ~30*scale; right TitleBlock starts at ~356*scale
            return fx, fy, fx + 12.0 * tb_scale, fy + 34.0 * tb_scale, 340.0 * tb_scale, 250.0 * tb_scale
        return fx, fy, fx + 400.0, fy + 2100.0, frame_w - 800.0, frame_h - 2500.0

    def sheet_origin(idx: int) -> Tuple[float, float, float, float]:
        fx, fy, zx0, zy0, zw, zh = sheet_zone(idx)
        left_pad = 1200.0
        right_pad = 3600.0
        bot_pad = 1300.0
        content_w = left_pad + site_w + right_pad
        content_h = bot_pad + site_h + 1500.0
        xm = max(0.0, (zw - content_w) / 2.0)
        ym = max(0.0, (zh - content_h) / 2.0)
        dx = zx0 + xm + left_pad - site_min_x
        dy = zy0 + ym + bot_pad - site_min_y
        return fx, fy, dx, dy

    def draw_frame(idx: int, code: str, title: str) -> Tuple[float, float]:
        fx, fy, _, _, _, _ = sheet_zone(idx)
        if use_std_titleblock and tb_block_name:
            _place_standard_titleblock(
                msp, tb_block_name, fx, fy, tb_scale, code, title,
                brand_title, project_name, subtitle,
                designer_name=designer_name, issue_date=date_str,
                layer_frame="KHUNG_TEN", text_layer=text_layer,
            )
        else:
            _draw_sheet_frame(
                msp, fx, fy, frame_w, frame_h, code, title,
                brand_title, project_name, subtitle,
                designer_name=designer_name, issue_date=date_str,
                layer_frame="KHUNG_TEN",
            )
        return fx, fy

    # Categorize all approved items
    tables = [it for it in data.items if it.role in ("TABLE_4", "TABLE_2", "TABLE_6")]
    counters = [it for it in data.items if it.role in ("SERVE_COUNTER", "PHO_COUNTER", "COMBINED_KITCHEN_COUNTER")]
    gas_stoves = [it for it in data.items if it.role == "GAS_STOVE"]
    bone_pots = [it for it in data.items if it.role in ("BONE_POT", "BACK_KITCHEN")]
    rice_cookers = [it for it in data.items if it.role == "RICE_COOKER"]
    chopping_tables = [it for it in data.items if it.role in ("CHOPPING_TABLE", "PREP_TABLE")]
    dish_racks = [it for it in data.items if it.role == "DISH_RACK"]
    freezers = [it for it in data.items if it.role == "FREEZER"]
    kitchen_fridges = [it for it in data.items if it.role == "FRIDGE_KITCHEN"]
    dishwashes = [it for it in data.items if it.role in ("DISHWASH_ZONE", "DISHWASHER_POSEIDON", "DISHWASHER_ULTRA18", "FLOOR_WASH_AREA")]
    dryers = [it for it in data.items if it.role == "DRYER_CABINET"]
    logo_walls = [it for it in data.items if it.role == "LOGO_WALL"]
    drink_fridges = [it for it in data.items if it.role == "DRINK_FRIDGE"]
    than_tais = [it for it in data.items if it.role == "THAN_TAI"]
    cashiers = [it for it in data.items if it.role == "CASHIER"]
    wcs = [it for it in data.items if it.role == "WC_ZONE"]
    total_seats = sum(it.seats for it in tables)
    entrance_cx = _compute_entrance_center_x(data)
    dim_override = {"dimtxt": 145.0, "dimasz": 95.0, "dimexe": 75.0, "dimexo": 55.0}

    def draw_shell(dx: float, dy: float, original_full_color: bool = False) -> None:
        if has_passthrough_base:
            blk_ref = "ARCHITECT_BASE_ORIG" if original_full_color else "ARCHITECT_BASE_DIMMED"
            msp.add_blockref(blk_ref, (round(dx, 2), round(dy, 2)), dxfattribs={"layer": "BG_EQUIP" if not original_full_color else wall_layer})
            return
        draw_architectural_shell(
            msp=msp,
            boundary_polygon=data.boundary_pts,
            obstacles=data.obstacles,
            wall_layer=wall_layer,
            door_layer=door_layer,
            dx=dx,
            dy=dy,
            entrance_center_x=entrance_cx,
            doc=doc,
            hatch_walls=True,
        )

    def draw_bg_equipment(dx: float, dy: float, layer_override: str = "BG_EQUIP") -> None:
        if has_passthrough_base:
            return  # Already included 1:1 inside ARCHITECT_BASE_ORIG / ARCHITECT_BASE_DIMMED
        for it in data.items:
            if it.block_name in doc.blocks:
                msp.add_blockref(
                    it.block_name,
                    (round(it.x + dx, 1), round(it.y + dy, 1)),
                    dxfattribs={"layer": layer_override, "rotation": it.rotation_deg},
                )

    # =========================================================================
    # SHEET 1: KT-01 — MẶT BẰNG CÔNG NĂNG
    # =========================================================================
    fx, fy, dx, dy = sheet_origin(0)
    draw_frame(0, "KT-01", "MẶT BẰNG CÔNG NĂNG")
    draw_shell(dx, dy, original_full_color=True)
    draw_bg_equipment(dx, dy, layer_override=furn_layer)
    # Overall dims + top-row equipment dim chain
    dw = msp.add_linear_dim(
        base=(site_min_x + dx, site_min_y + dy - 950.0),
        p1=(site_min_x + dx, site_min_y + dy),
        p2=(site_max_x + dx, site_min_y + dy),
        override=dim_override,
        dxfattribs={"layer": dim_layer},
    )
    dw.render()
    dh = msp.add_linear_dim(
        base=(site_min_x + dx - 850.0, site_min_y + dy),
        p1=(site_min_x + dx, site_min_y + dy),
        p2=(site_min_x + dx, site_max_y + dy),
        angle=90,
        override=dim_override,
        dxfattribs={"layer": dim_layer},
    )
    dh.render()
    # Equipment dim chain along top wall
    top_eq = sorted(
        [it for it in data.items if (it.cy + it.d_mm / 2.0) >= (site_max_y - 450.0) and it.w_mm >= 400.0 and it.role != "WC_ZONE"],
        key=lambda i: i.cx,
    )
    for it in top_eq:
        ex1 = it.cx - it.w_mm / 2.0 + dx
        ex2 = it.cx + it.w_mm / 2.0 + dx
        ed = msp.add_linear_dim(
            base=(ex1, site_max_y + dy + 480.0),
            p1=(ex1, site_max_y + dy + 220.0),
            p2=(ex2, site_max_y + dy + 220.0),
            override={"dimtxt": 115.0, "dimasz": 75.0, "dimexe": 60.0, "dimexo": 45.0},
            dxfattribs={"layer": dim_layer},
        )
        ed.render()
    msp.add_mtext(
        f"MẶT BẰNG CÔNG NĂNG\\PTỔNG SỐ CHỖ NGỒI: {total_seats} GHẾ\\PKIỂU BẾP–QUẦY: {data.kitchen_mode}",
        dxfattribs={"layer": text_layer, "char_height": 180.0, "insert": (site_max_x + dx + 550.0, site_max_y + dy)},
    )
    # Also carry over 50x50 kitchen enclosure frame polylines onto KT-01
    for pts in data.new_partitions:
        shifted = [(x + dx, y + dy) for x, y in pts]
        msp.add_lwpolyline(shifted, close=(len(shifted) >= 3), dxfattribs={"layer": "PARTITION_NEW"})

    # =========================================================================
    # SHEET 2: KT-02 — MẶT BẰNG XÂY TƯỜNG, KHUNG VÁCH QUÂY QUẦY BẾP & ĐỊNH VỊ
    # =========================================================================
    fx, fy, dx, dy = sheet_origin(1)
    draw_frame(1, "KT-02", "MẶT BẰNG XÂY TƯỜNG, KHUNG VÁCH QUÂY QUẦY BẾP & ĐỊNH VỊ")
    draw_shell(dx, dy)
    wall_len_m = 0.0
    for pts in data.new_walls:
        shifted = [(x + dx, y + dy) for x, y in pts]
        msp.add_lwpolyline(shifted, close=(len(shifted) >= 3), dxfattribs={"layer": "WALL_NEW"})
        for i in range(len(pts) - 1):
            wall_len_m += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) / 1000.0
        if len(shifted) >= 3:
            hatch = msp.add_hatch(color=252, dxfattribs={"layer": "HATCH"})
            hatch.set_pattern_fill("ANSI31", scale=12.0)
            hatch.paths.add_polyline_path(shifted, is_closed=True)

    partition_len_m = 0.0
    for pts in data.new_partitions:
        shifted = [(x + dx, y + dy) for x, y in pts]
        msp.add_lwpolyline(shifted, close=(len(shifted) >= 3), dxfattribs={"layer": "PARTITION_NEW"})
        for i in range(len(pts) - 1):
            partition_len_m += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) / 1000.0

    counter_linear_m = 0.0
    arch_items = [it for it in data.items if it.role not in ("TABLE_4", "TABLE_2", "TABLE_6")]
    for it in arch_items:
        if it.block_name in doc.blocks:
            msp.add_blockref(
                it.block_name,
                (round(it.x + dx, 1), round(it.y + dy, 1)),
                dxfattribs={"layer": "WALL_NEW", "rotation": it.rotation_deg},
            )
        if it.role in ("SERVE_COUNTER", "PHO_COUNTER", "COMBINED_KITCHEN_COUNTER", "CASHIER"):
            counter_linear_m += max(it.w_mm, it.d_mm) / 1000.0
        if it.role in ("SERVE_COUNTER", "PHO_COUNTER", "COMBINED_KITCHEN_COUNTER", "WC_ZONE") and it.w_mm > 400:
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
    msp.add_mtext(
        f"VÁCH LOGO THƯƠNG HIỆU: {logo_wall_text}\\P(Ốp gỗ nan + hộp đèn chuẩn nhận diện)",
        dxfattribs={"layer": text_layer, "char_height": 175.0, "insert": (site_max_x + dx + 550.0, site_max_y + dy)},
    )

    # =========================================================================
    # SHEET 3: KT-03 — MẶT BẰNG CẤP THOÁT NƯỚC (Tách riêng, Leader kéo ra ngoài!)
    # =========================================================================
    fx, fy, dx, dy = sheet_origin(2)
    kt03_dx, kt03_dy = dx, dy
    draw_frame(2, "KT-03", "MẶT BẰNG CẤP THOÁT NƯỚC")
    draw_shell(dx, dy)
    draw_bg_equipment(dx, dy, layer_override="BG_EQUIP")

    has_grease_trap = False
    # 1. Draw 250mm hatched floor drainage trench along hot cooking strip (Gas Stove + Bone Pot)
    hot_items = gas_stoves + bone_pots
    if hot_items:
        tx1 = min(it.cx - it.w_mm / 2.0 for it in hot_items) + dx
        tx2 = max(it.cx + it.w_mm / 2.0 for it in hot_items) + dx
        ty_top = min(it.cy - it.d_mm / 2.0 for it in hot_items) + dy - 40.0
        ty_bot = ty_top - 250.0
        trench_pts = [(tx1, ty_bot), (tx2, ty_bot), (tx2, ty_top), (tx1, ty_top)]
        msp.add_lwpolyline(trench_pts, close=True, dxfattribs={"layer": mep_plumb_layer})
        try:
            th = msp.add_hatch(color=5, dxfattribs={"layer": mep_plumb_layer})
            th.set_pattern_fill("ANSI31", scale=12.0)
            th.paths.add_polyline_path(trench_pts, is_closed=True)
        except Exception:
            pass
        # Dimension trench length
        tdim = msp.add_linear_dim(
            base=(tx1, ty_bot - 220.0),
            p1=(tx1, ty_bot),
            p2=(tx2, ty_bot),
            override={"dimtxt": 110.0, "dimasz": 70.0, "dimexe": 55.0, "dimexo": 45.0},
            dxfattribs={"layer": dim_layer},
        )
        tdim.render()
        # External leader to left for trench spec
        _add_external_leader(
            msp,
            (tx1 + 150.0, 0.5 * (ty_bot + ty_top)),
            (site_min_x + dx - 420.0, 0.5 * (ty_bot + ty_top)),
            (site_min_x + dx - 750.0, 0.5 * (ty_bot + ty_top)),
            "Rãnh thoát sàn 250, sâu 200\n(xem chi tiết KT-04)\nĐấu nối ống thoát nước phi 200",
            char_h=120.0,
            layer=mep_plumb_layer,
            text_layer=text_layer,
            align_right=True,
        )

    # 2. Water supply (2 faucets: equipment + 8m spray hose) via External Leaders
    if gas_stoves:
        gs = gas_stoves[0]
        msp.add_blockref(sym_faucet, (gs.cx + dx, gs.cy + dy + gs.d_mm * 0.4), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["FAUCET_SINK"] += 1
        _add_external_leader(
            msp,
            (gs.cx + dx, gs.cy + dy + gs.d_mm * 0.4),
            (gs.cx + dx, site_max_y + dy + 650.0),
            (gs.cx + dx - 450.0, site_max_y + dy + 650.0),
            "Cấp nước bếp ga: Đầu 2 vòi\n(1 cho bếp ga + 1 vòi dài 8m xịt rửa)",
            char_h=120.0,
            layer=mep_plumb_layer,
            text_layer=text_layer,
            align_right=True,
        )

    for bp in bone_pots:
        msp.add_blockref(sym_faucet, (bp.cx + dx, bp.cy + dy + bp.d_mm * 0.4), dxfattribs={"layer": mep_plumb_layer})
        msp.add_blockref(sym_drain, (bp.cx + dx, bp.cy + dy - bp.d_mm * 0.4), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["FAUCET_SINK"] += 1
        mep_counts["FLOOR_DRAIN"] += 1
        _add_external_leader(
            msp,
            (bp.cx + dx, bp.cy + dy + bp.d_mm * 0.4),
            (bp.cx + dx + 250.0, site_max_y + dy + 750.0),
            (bp.cx + dx + 700.0, site_max_y + dy + 750.0),
            "Cấp nước Nồi xương: Đầu 2 vòi\n(1 rửa tay + 1 vòi dài 8m bơm rửa nồi xương)",
            char_h=120.0,
            layer=mep_plumb_layer,
            text_layer=text_layer,
        )

    for cnt in counters:
        msp.add_blockref(sym_faucet, (cnt.cx + dx - 250, cnt.cy + dy), dxfattribs={"layer": mep_plumb_layer})
        msp.add_blockref(sym_drain, (cnt.cx + dx + 250, cnt.cy + dy), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["FAUCET_SINK"] += 1
        mep_counts["FLOOR_DRAIN"] += 1
        if not has_grease_trap:
            msp.add_blockref(sym_grease, (cnt.cx + dx + 450, cnt.cy + dy - 260), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["GREASE_TRAP"] += 1
            has_grease_trap = True

    for dw in dishwashes:
        msp.add_blockref(sym_faucet, (dw.cx + dx - 150, dw.cy + dy), dxfattribs={"layer": mep_plumb_layer})
        msp.add_blockref(sym_drain, (dw.cx + dx + 150, dw.cy + dy), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["FAUCET_SINK"] += 1
        mep_counts["FLOOR_DRAIN"] += 1
        _add_external_leader(
            msp,
            (dw.cx + dx, dw.cy + dy),
            (site_max_x + dx + 420.0, dw.cy + dy),
            (site_max_x + dx + 750.0, dw.cy + dy),
            "Cấp nước khu rửa bát: Đầu 2 vòi\n(1 cho máy rửa bát + 1 vòi dài 8m xịt rửa)",
            char_h=120.0,
            layer=mep_plumb_layer,
            text_layer=text_layer,
        )
        if not has_grease_trap:
            msp.add_blockref(sym_grease, (dw.cx + dx, dw.cy + dy - 240), dxfattribs={"layer": mep_plumb_layer})
            mep_counts["GREASE_TRAP"] += 1
            has_grease_trap = True

    for wc in wcs:
        msp.add_blockref(sym_drain, (wc.cx + dx, wc.cy + dy), dxfattribs={"layer": mep_plumb_layer})
        msp.add_blockref(sym_faucet, (wc.cx + dx - 220, wc.cy + dy), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["FLOOR_DRAIN"] += 1
        mep_counts["FAUCET_SINK"] += 1

    # =========================================================================
    # SHEET 4: KT-04 — CHI TIẾT MÁNG THOÁT NƯỚC (PDF Page 3)
    # =========================================================================
    _, _, zx0, zy0, zw, zh = sheet_zone(3)
    draw_frame(3, "KT-04", "CHI TIẾT MÁNG THOÁT NƯỚC")
    draw_detail_drain_trench(msp, zx0, zy0, zw, zh, layer_main=furn_layer, dim_layer=dim_layer, text_layer=text_layer)

    # =========================================================================
    # SHEET 5: KT-05 — MẶT BẰNG THIẾT BỊ (TRẦN – ĐÈN – QUẠT & HÚT MÙI)
    # =========================================================================
    fx, fy, dx, dy = sheet_origin(4)
    kt05_dx, kt05_dy = dx, dy
    draw_frame(4, "KT-05", "MẶT BẰNG THIẾT BỊ (TRẦN – ĐÈN – QUẠT & HÚT MÙI)")
    draw_shell(dx, dy)
    draw_bg_equipment(dx, dy, layer_override="BG_EQUIP")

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

    # 3. Wall fans evenly along dining walls
    min_fans = max(2, round(total_seats / 10))
    fan_y_step = max(2400.0, site_h / (min_fans / 2 + 1))
    fy_pos = site_min_y + 1800.0
    while fy_pos < site_max_y - 1200.0 and mep_counts["FAN_WALL"] < min_fans + 2:
        msp.add_blockref(sym_fan, (site_min_x + dx + 180.0, fy_pos + dy), dxfattribs={"layer": ceil_layer})
        msp.add_blockref(sym_fan, (site_max_x + dx - 180.0, fy_pos + dy), dxfattribs={"layer": ceil_layer})
        mep_counts["FAN_WALL"] += 2
        fy_pos += fan_y_step

    # 4. Small ceiling fans in kitchen & serving zone (PDF Page 4)
    if hot_items:
        kx_mid = 0.5 * (min(i.cx for i in hot_items) + max(i.cx for i in hot_items))
        ky_mid = min(i.cy for i in hot_items) - 850.0
        msp.add_blockref(sym_fan_ceil, (kx_mid + dx, ky_mid + dy), dxfattribs={"layer": ceil_layer})
        mep_counts["FAN_CEILING"] += 1
    for cnt in counters:
        msp.add_blockref(sym_fan_ceil, (cnt.cx + dx, cnt.cy + dy + 200.0), dxfattribs={"layer": ceil_layer})
        mep_counts["FAN_CEILING"] += 1

    # 5. Industrial Exhaust Hoods (cao trên 2m) over [Gas Stove + Bone Pot] and Serving Counter
    if hot_items:
        hx1 = min(i.cx - i.w_mm / 2.0 for i in hot_items) + dx - 40.0
        hx2 = max(i.cx + i.w_mm / 2.0 for i in hot_items) + dx + 40.0
        hy1 = min(i.cy - i.d_mm / 2.0 for i in hot_items) + dy - 60.0
        hy2 = max(i.cy + i.d_mm / 2.0 for i in hot_items) + dy + 40.0
        msp.add_lwpolyline([(hx1, hy1), (hx2, hy1), (hx2, hy2), (hx1, hy2)], close=True, dxfattribs={"layer": "HVAC_EXHAUST"})
        mep_counts["EXHAUST_HOOD"] += 1
        _add_external_leader(
            msp,
            (0.5 * (hx1 + hx2), hy2),
            (0.5 * (hx1 + hx2), site_max_y + dy + 650.0),
            (0.5 * (hx1 + hx2) + 550.0, site_max_y + dy + 650.0),
            "Quạt hút mùi công nghiệp cao trên 2m\n(Phủ trọn Bếp ga CN + Nồi xương)",
            char_h=125.0,
            layer="HVAC_EXHAUST",
            text_layer=text_layer,
        )
    for cnt in counters:
        hw = max(cnt.w_mm * 0.75, 900.0) / 2.0
        hd = max(cnt.d_mm * 0.75, 650.0) / 2.0
        msp.add_lwpolyline(
            [
                (cnt.cx + dx - hw, cnt.cy + dy - hd),
                (cnt.cx + dx + hw, cnt.cy + dy - hd),
                (cnt.cx + dx + hw, cnt.cy + dy + hd),
                (cnt.cx + dx - hw, cnt.cy + dy + hd),
            ],
            close=True,
            dxfattribs={"layer": "HVAC_EXHAUST"},
        )
        mep_counts["EXHAUST_HOOD"] += 1

    # =========================================================================
    # SHEET 6: KT-06 — MẶT BẰNG ĐIỆN Ổ CẮM (Tách riêng + Tự tính MCCB tổng + Leader!)
    # =========================================================================
    fx, fy, dx, dy = sheet_origin(5)
    draw_frame(5, "KT-06", "MẶT BẰNG ĐIỆN Ổ CẮM")
    draw_shell(dx, dy)
    draw_bg_equipment(dx, dy, layer_override="BG_EQUIP")

    # Dynamically compute main kitchen electrical load from ACTUAL placed equipment!
    elec_equip_counts: Dict[str, int] = {
        "NOI_CHAN": len(counters),
        "NOI_CHAN_NOI": len(counters),
        "BONE_POT": len(bone_pots) + sum(1 for c in counters if c.role == "COMBINED_KITCHEN_COUNTER"),
        "RICE_COOKER": len(rice_cookers),
        "DISHWASHER_POSEIDON": sum(1 for d in dishwashes if "POSEIDON" in d.block_name.upper() or d.role == "DISHWASHER_POSEIDON"),
        "DISHWASHER_ULTRA18": sum(1 for d in dishwashes if "ULTRA18" in d.block_name.upper() or d.role == "DISHWASHER_ULTRA18"),
        "DRYER_CABINET": len(dryers),
        "EXHAUST_FAN": max(1, mep_counts.get("EXHAUST_HOOD", 0)) if (hot_items or counters) else 0,
        "FREEZER": len(freezers),
        "FRIDGE_KITCHEN": len(kitchen_fridges),
        "DRINK_FRIDGE": len(drink_fridges),
    }
    elec_summary = calculate_kitchen_electrical_load(elec_equip_counts)

    # 1. Main Kitchen Electrical Panel (auto-sized MCCB & cable!) with External Leader to RIGHT (upper)
    if counters or hot_items:
        panel_x = site_max_x + dx - 120.0
        panel_y = site_max_y + dy - 550.0
        msp.add_blockref(sym_panel_main, (panel_x, panel_y), dxfattribs={"layer": mep_elec_layer})
        mep_counts["MEP_PANEL_MAIN"] += 1
        _add_external_leader(
            msp,
            (panel_x, panel_y),
            (site_max_x + dx + 450.0, panel_y + 250.0),
            (site_max_x + dx + 850.0, panel_y + 250.0),
            elec_summary.panel_label,
            char_h=120.0,
            layer=mep_elec_layer,
            text_layer=text_layer,
        )

    # 2. Serving Counter 2x 3P-32A (Nồi Chan + Nồi Chần)
    for cnt in counters:
        msp.add_blockref(sym_3phase_32a, (cnt.cx + dx - 220, cnt.cy + dy), dxfattribs={"layer": mep_elec_layer})
        msp.add_blockref(sym_3phase_32a, (cnt.cx + dx + 220, cnt.cy + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["MEP_3PHASE_32A"] += 2
        if cnt.role == "COMBINED_KITCHEN_COUNTER":
            msp.add_blockref(sym_3phase_40a, (cnt.cx + dx, cnt.cy + dy - 260), dxfattribs={"layer": mep_elec_layer})
            mep_counts["MEP_3PHASE_40A"] += 1
        _add_external_leader(
            msp,
            (cnt.cx + dx, cnt.cy + dy),
            (site_min_x + dx - 420.0, cnt.cy + dy),
            (site_min_x + dx - 800.0, cnt.cy + dy),
            "ĐẦU CHỜ NỒI CHAN & NỒI CHẦN\nMỗi nồi: AT 3P 32A - DÂY 4x6",
            char_h=120.0,
            layer=mep_elec_layer,
            text_layer=text_layer,
            align_right=True,
        )

    # 3. Bone Pot 3P-40A dây 4x10
    for bp in bone_pots:
        msp.add_blockref(sym_3phase_40a, (bp.cx + dx, bp.cy + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["MEP_3PHASE_40A"] += 1
        _add_external_leader(
            msp,
            (bp.cx + dx, bp.cy + dy),
            (bp.cx + dx, site_max_y + dy + 650.0),
            (bp.cx + dx + 450.0, site_max_y + dy + 650.0),
            "ĐẦU CHỜ CHO NỒI XƯƠNG\nAT 3P 40A - DÂY 4x10",
            char_h=120.0,
            layer=mep_elec_layer,
            text_layer=text_layer,
        )

    # 4. Optional Rice Cooker 3P-50A dây 4x10
    for rc in rice_cookers:
        msp.add_blockref(sym_3phase_50a, (rc.cx + dx, rc.cy + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["MEP_3PHASE_50A"] += 1
        _add_external_leader(
            msp,
            (rc.cx + dx, rc.cy + dy),
            (rc.cx + dx, site_max_y + dy + 1100.0),
            (rc.cx + dx + 450.0, site_max_y + dy + 1100.0),
            "ĐẦU CHỜ CHO TỦ CƠM\nAT 3P 50A - DÂY 4x10",
            char_h=120.0,
            layer=mep_elec_layer,
            text_layer=text_layer,
        )

    # 5. Exhaust Fan 1100W power point
    if hot_items:
        gs0 = hot_items[0]
        _add_external_leader(
            msp,
            (gs0.cx + dx, gs0.cy + dy + 220.0),
            (gs0.cx + dx - 150.0, site_max_y + dy + 650.0),
            (gs0.cx + dx - 550.0, site_max_y + dy + 650.0),
            "ĐẦU CHỜ QUẠT HÚT MÙI LY TÂM 1100W\nAT 2P 16A - DÂY Cu 3x2.5mm2 - CÓ TIẾP ĐỊA",
            char_h=115.0,
            layer=mep_elec_layer,
            text_layer=text_layer,
            align_right=True,
        )

    # 6. Dishwash electrical points (POSEIDON 2P-40A 3x6 vs ULTRA18+Dryer 2 sources vs FLOOR_WASH 0 elec)
    for dw in dishwashes:
        bn_up = dw.block_name.upper()
        is_poseidon = "POSEIDON" in bn_up or dw.role == "DISHWASHER_POSEIDON"
        is_ultra18 = ("ULTRA18" in bn_up) or ("M18" in bn_up) or dw.role == "DISHWASHER_ULTRA18"
        if is_poseidon:
            msp.add_blockref(sym_2phase_40a, (dw.cx + dx, dw.cy + dy), dxfattribs={"layer": mep_elec_layer})
            mep_counts["MEP_POSEIDON_CB"] += 1
            _add_external_leader(
                msp,
                (dw.cx + dx, dw.cy + dy),
                (site_max_x + dx + 450.0, dw.cy + dy - 420.0),
                (site_max_x + dx + 850.0, dw.cy + dy - 420.0),
                "ĐẦU CHỜ CHO MÁY RỬA BÁT POSEIDON\nAT 2P 40A - DÂY 3x6",
                char_h=120.0,
                layer=mep_elec_layer,
                text_layer=text_layer,
            )
        elif is_ultra18:
            msp.add_blockref(sym_outlet, (dw.cx + dx - 180, dw.cy + dy), dxfattribs={"layer": mep_elec_layer})
            msp.add_blockref(sym_outlet, (dw.cx + dx + 180, dw.cy + dy), dxfattribs={"layer": mep_elec_layer})
            mep_counts["OUTLET"] += 2
            _add_external_leader(
                msp,
                (dw.cx + dx, dw.cy + dy),
                (site_max_x + dx + 450.0, dw.cy + dy),
                (site_max_x + dx + 850.0, dw.cy + dy),
                "2 NGUỒN RIÊNG: MÁY SIÊU ÂM 1M8 + TỦ SẤY 1M2\n(AT 2P 32A / 20A)",
                char_h=118.0,
                layer=mep_elec_layer,
                text_layer=text_layer,
            )

    # 7. Dedicated OC H400 outlets at Freezer, Kitchen Fridge, Cashier, Drink Fridge, Thần Tài, Logo Wall
    for ap in freezers + kitchen_fridges + cashiers + drink_fridges + than_tais + logo_walls:
        msp.add_blockref(sym_outlet, (ap.cx + dx, ap.cy + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["OUTLET"] += 1
        if ap.role in ("FREEZER", "FRIDGE_KITCHEN"):
            msp.add_mtext(
                "OC H400",
                dxfattribs={"layer": mep_elec_layer, "char_height": 85.0, "attachment_point": 5, "insert": (ap.cx + dx, ap.cy + dy + ap.d_mm * 0.5 + 110.0)},
            )

    target_wall_outlets = max(4, round(total_seats / 5))
    y_step = max(2200.0, site_h / (target_wall_outlets / 2 + 1))
    cur_y = site_min_y + 1500.0
    while cur_y < site_max_y - 1000.0 and mep_counts["OUTLET"] < target_wall_outlets + 2:
        msp.add_blockref(sym_outlet, (site_min_x + dx + 120.0, cur_y + dy), dxfattribs={"layer": mep_elec_layer})
        msp.add_blockref(sym_outlet, (site_max_x + dx - 120.0, cur_y + dy), dxfattribs={"layer": mep_elec_layer})
        mep_counts["OUTLET"] += 2
        cur_y += y_step

    # =========================================================================
    # SHEETS 7..12: KT-07..KT-12 — 6 PARAMETRIC FABRICATION DETAIL SHEETS
    # =========================================================================
    ov = overrides or {}
    ceil_h = max(2600.0, min(4500.0, float(ov.get("ceiling_height_mm") or ceiling_height_mm or 3100.0)))
    det_counter_len = float(ov.get("counter_len_mm") or max((max(c.w_mm, c.d_mm) for c in counters), default=3600.0))
    det_counter_d = float(ov.get("counter_depth_mm") or min((min(c.w_mm, c.d_mm) for c in counters), default=900.0))
    det_counter_d = max(750.0, min(1100.0, det_counter_d))
    det_chop_w = float(ov.get("chopping_w_mm") or max((max(c.w_mm, c.d_mm) for c in chopping_tables), default=1200.0))
    det_chop_d = float(ov.get("chopping_d_mm") or min((min(c.w_mm, c.d_mm) for c in chopping_tables), default=600.0))
    det_rack_w = float(ov.get("dish_rack_w_mm") or max((max(r.w_mm, r.d_mm) for r in dish_racks), default=1500.0))
    det_rack_d = float(ov.get("dish_rack_d_mm") or min((min(r.w_mm, r.d_mm) for r in dish_racks), default=600.0))
    det_cash_w = float(ov.get("cashier_w_mm") or max((max(c.w_mm, c.d_mm) for c in cashiers), default=1000.0))
    det_cash_d = float(ov.get("cashier_d_mm") or min((min(c.w_mm, c.d_mm) for c in cashiers), default=600.0))

    # Derive actual side-face enclosure length from override or kitchen/counter bbox
    if ov.get("side_len_mm"):
        det_side_len = max(1800.0, min(5500.0, float(ov["side_len_mm"])))
    else:
        kit_enc_items = counters + gas_stoves + bone_pots
        if kit_enc_items:
            enc_x1 = min(it.cx - it.w_mm / 2.0 for it in kit_enc_items)
            enc_x2 = max(it.cx + it.w_mm / 2.0 for it in kit_enc_items)
            enc_y1 = min(it.cy - it.d_mm / 2.0 for it in kit_enc_items)
            enc_y2 = max(it.cy + it.d_mm / 2.0 for it in kit_enc_items)
            span_x = enc_x2 - enc_x1 + 100.0
            span_y = enc_y2 - enc_y1 + 100.0
            det_side_len = span_x if abs(span_y - det_counter_len) < abs(span_x - det_counter_len) else span_y
            det_side_len = max(1800.0, min(5000.0, round(det_side_len, 0)))
        else:
            det_side_len = 3200.0
    det_door_w = float(ov.get("kitchen_door_w_mm") or (1200.0 if det_side_len >= 2200.0 else 900.0))

    # KT-07: MẶT CHÍNH QUẦY BẾP (3 tiers, default H=3100 / ceiling_height_mm)
    _, _, zx0, zy0, zw, zh = sheet_zone(6)
    draw_frame(6, "KT-07", "MẶT CHÍNH QUẦY BẾP")
    draw_detail_counter_front(
        msp, zx0, zy0, zw, zh,
        counter_len_mm=det_counter_len, total_h_mm=ceil_h,
        layer_main=furn_layer, dim_layer=dim_layer, text_layer=text_layer,
    )

    # KT-08: MẶT BÊN QUẦY BẾP (NEW — PDF Page 6)
    _, _, zx0, zy0, zw, zh = sheet_zone(7)
    draw_frame(7, "KT-08", "MẶT BÊN QUẦY BẾP")
    draw_detail_counter_side(
        msp, zx0, zy0, zw, zh,
        side_len_mm=det_side_len, total_h_mm=ceil_h, door_w_mm=det_door_w,
        layer_main=furn_layer, dim_layer=dim_layer, text_layer=text_layer,
    )

    # KT-09: BÀN RA ĐỒ
    _, _, zx0, zy0, zw, zh = sheet_zone(8)
    draw_frame(8, "KT-09", "BÀN RA ĐỒ")
    draw_detail_serve_table(msp, zx0, zy0, zw, zh, counter_len_mm=det_counter_len, counter_d_mm=det_counter_d, layer_main=furn_layer, dim_layer=dim_layer, text_layer=text_layer)

    # KT-10: BÀN CHẶT XƯƠNG, BÀN SƠ CHẾ
    _, _, zx0, zy0, zw, zh = sheet_zone(9)
    draw_frame(9, "KT-10", "BÀN CHẶT XƯƠNG, BÀN SƠ CHẾ")
    draw_detail_chopping_prep_table(msp, zx0, zy0, zw, zh, table_w_mm=det_chop_w, table_d_mm=det_chop_d, layer_main=furn_layer, dim_layer=dim_layer, text_layer=text_layer)

    # KT-11: KỆ BÁT
    _, _, zx0, zy0, zw, zh = sheet_zone(10)
    draw_frame(10, "KT-11", "KỆ BÁT")
    draw_detail_dish_rack(msp, zx0, zy0, zw, zh, rack_w_mm=det_rack_w, rack_d_mm=det_rack_d, layer_main=furn_layer, dim_layer=dim_layer, text_layer=text_layer)

    # KT-12: BÀN THU NGÂN (NEW — PDF Page 10)
    _, _, zx0, zy0, zw, zh = sheet_zone(11)
    draw_frame(11, "KT-12", "BÀN THU NGÂN")
    draw_detail_cashier_desk(
        msp, zx0, zy0, zw, zh,
        desk_w_mm=det_cash_w, desk_d_mm=max(550.0, min(700.0, det_cash_d)), desk_h_mm=1000.0,
        layer_main=furn_layer, dim_layer=dim_layer, text_layer=text_layer,
    )

    # =========================================================================
    # AUTO-PATCH (REAL DXF + BOQ INSERTION) BEFORE SAVING DXF & AUDITING
    # =========================================================================
    applied_patches: List[str] = []

    required_min_fans = max(2, round(total_seats / 10))
    if mep_counts["FAN_WALL"] < required_min_fans:
        missing_fans = required_min_fans - mep_counts["FAN_WALL"]
        y_span = max(800.0, site_h - 1600.0)
        for idx_f in range(missing_fans):
            frac = (idx_f + 1) / (missing_fans + 1)
            py = site_min_y + 800.0 + frac * y_span
            px = (site_min_x + 180.0) if (idx_f % 2 == 0) else (site_max_x - 180.0)
            msp.add_blockref(sym_fan, (px + kt05_dx, py + kt05_dy), dxfattribs={"layer": ceil_layer})
        mep_counts["FAN_WALL"] += missing_fans
        applied_patches.append(
            f"Auto-Patch KT-05: Đã chèn bổ sung {missing_fans} quạt ({sym_fan}) đạt tối thiểu {required_min_fans} cái cho {total_seats} ghế."
        )

    if (counters or hot_items or dishwashes) and mep_counts["GREASE_TRAP"] == 0:
        gx_trap = site_min_x + 450.0 + kt03_dx
        gy_trap = site_max_y - 450.0 + kt03_dy
        msp.add_blockref(sym_grease, (gx_trap, gy_trap), dxfattribs={"layer": mep_plumb_layer})
        mep_counts["GREASE_TRAP"] += 1
        has_grease_trap = True
        applied_patches.append(
            f"Auto-Patch KT-03: Đã chèn bổ sung 1 Hố ga tách mỡ ({sym_grease}) tại góc thoát nước cuối nhà."
        )

    # Save combined 12-sheet DXF
    safe_proj = re.sub(r"[^A-Za-z0-9_\-]+", "_", project_name).strip("_") or "project"
    prefix = standards.brand_overrides.file_prefix
    out_dxf = output_dir / f"{prefix}_{safe_proj}_KT01_KT12.dxf"
    doc.saveas(str(out_dxf))

    # Render PNG overview of KT-01..KT-12
    out_preview_png = output_dir / f"{prefix}_{safe_proj}_KT01_KT12_preview.png"
    _render_dxf_preview_png(out_dxf, out_preview_png, dpi=130)

    # Export 12-page A3 PDF (KT-01..KT-12)
    sheet_windows = [
        (idx * sheet_pitch_x, 0.0, idx * sheet_pitch_x + frame_w, frame_h)
        for idx in range(12)
    ]
    out_pdf = output_dir / f"{prefix}_{safe_proj}_KT01_KT12.pdf"
    plot_dxf_sheets_to_pdf(out_dxf, out_pdf, sheet_windows)

    # Phase 3 Reference Benchmark Audit
    ref_dir = reference_brand_dir or (Path(__file__).resolve().parent.parent / "brands" / (standards.base_brand_id or standards.brand_id))
    scorecard = audit_tech_drawing_against_references(
        total_seats=total_seats,
        kitchen_mode=data.kitchen_mode,
        mep_counts=dict(mep_counts),
        has_grease_trap=has_grease_trap or (len(counters) == 0 and len(hot_items) == 0 and len(dishwashes) == 0),
        has_mandatory_notes=True,
        brand_dir=ref_dir,
        applied_patches=applied_patches,
    )

    # Build exact 100%-matching BOQ rows (including dynamically calculated main electrical panel!)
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
        dw_boq_spec = "Máy 1800x800 + Tủ sấy 1270x600 (2 nguồn 2P-32A/20A)"
    else:
        dw_boq_name = "Khu Rửa bệt (2 vòi cấp nước + thoát sàn)"
        dw_boq_spec = "1200x600 mm (0 điện, nối bể tách mỡ)"

    # Compute exact kitchen enclosure frame BOQ quantities matching KT-07 & KT-08
    has_enclosure = len(counters) > 0
    front_m = det_counter_len / 1000.0 if has_enclosure else 0.0
    side_m = det_side_len / 1000.0 if has_enclosure else 0.0
    ceil_m = ceil_h / 1000.0
    top_band_m = max(0.4, (ceil_h - 2200.0) / 1000.0)
    door_w_m = det_door_w / 1000.0
    steel_50x50_md = round((front_m * 3.0 + side_m * 3.5 + ceil_m * 6.0), 2) if has_enclosure else 0.0
    glass_m2 = round(((front_m * 1.4 - 1.2 * 0.36) + max(0.4, side_m - door_w_m) * 1.4), 2) if has_enclosure else 0.0
    decal_cam_m2 = round((side_m * top_band_m + max(0.4, side_m - door_w_m) * 0.8 + door_w_m * 2.2), 2) if has_enclosure else 0.0
    menu_board_m2 = round(front_m * top_band_m, 2) if has_enclosure else 0.0

    boq_items: List[Dict[str, Any]] = [
        {"category": "Nội thất", "name": "Bàn ăn 4 chỗ (kèm ghế)", "spec": standards.blocks_catalog.get("TABLE_4").block_name if "TABLE_4" in standards.blocks_catalog else "TABLE_4", "unit": "Bộ", "qty": role_counts.get("TABLE_4", 0), "note": "Khớp 100% KT-01"},
        {"category": "Nội thất", "name": "Bàn ăn 2 chỗ (kèm ghế)", "spec": standards.blocks_catalog.get("TABLE_2").block_name if "TABLE_2" in standards.blocks_catalog else "TABLE_2", "unit": "Bộ", "qty": role_counts.get("TABLE_2", 0), "note": "Khớp 100% KT-01"},
        {"category": "Nội thất", "name": "Tổng số chỗ ngồi", "spec": "KPI mặt bằng", "unit": "Ghế", "qty": total_seats, "note": data.kitchen_mode},
        {"category": "Nội thất", "name": "Bàn Thu Ngân", "spec": f"{int(det_cash_w)}x{int(max(550.0, min(700.0, det_cash_d)))}xH1000 mm (Ván 17, 2 hộc kéo)", "unit": "Bộ", "qty": role_counts.get("CASHIER", 0), "note": "KT-01 / KT-12"},
        {"category": "Nội thất", "name": "Tủ Mát Bán Nước (khu khách)", "spec": "700x650 mm (áp sát đầu Quầy ra đồ)", "unit": "Chiếc", "qty": role_counts.get("DRINK_FRIDGE", 0), "note": "KT-01"},
        {"category": "Nội thất", "name": "Bàn Thần Tài góc cửa", "spec": "500x500 mm", "unit": "Bộ", "qty": role_counts.get("THAN_TAI", 0), "note": "KT-01"},
        {"category": "Thiết bị Bếp & Rửa", "name": "Bếp ga công nghiệp 2 họng", "spec": "1200/1800x700 mm", "unit": "Bộ", "qty": role_counts.get("GAS_STOVE", 0), "note": "KT-01 / KT-03"},
        {"category": "Thiết bị Bếp & Rửa", "name": "Nồi Xương hầm điện", "spec": "750x750 mm (AT 3P-40A dây 4x10)", "unit": "Bộ", "qty": role_counts.get("BONE_POT", 0), "note": "KT-01 / KT-06"},
        {"category": "Thiết bị Bếp & Rửa", "name": "Tủ cơm công nghiệp", "spec": "1400x700 mm (AT 3P-50A dây 4x10)", "unit": "Chiếc", "qty": role_counts.get("RICE_COOKER", 0), "note": "KT-01 / KT-06"},
        {"category": "Thiết bị Bếp & Rửa", "name": "Bàn chặt xương / Bàn sơ chế", "spec": f"{int(det_chop_w)}x{int(det_chop_d)}xH800 mm (Mặt đá 40)", "unit": "Chiếc", "qty": len(chopping_tables), "note": "KT-10"},
        {"category": "Thiết bị Bếp & Rửa", "name": "Tủ đông bếp", "spec": "1200x650 mm (OC H400)", "unit": "Chiếc", "qty": len(freezers), "note": "KT-01 / KT-06"},
        {"category": "Thiết bị Bếp & Rửa", "name": "Tủ mát bếp", "spec": "650x650 mm (OC H400)", "unit": "Chiếc", "qty": len(kitchen_fridges), "note": "KT-01 / KT-06"},
        {"category": "Thiết bị Bếp & Rửa", "name": dw_boq_name, "spec": dw_boq_spec, "unit": "Khu", "qty": dw_qty, "note": "KT-01 / KT-03 / KT-06"},
        {"category": "Thiết bị Bếp & Rửa", "name": "Kệ úp bát inox (gần khu rửa bát)", "spec": f"{int(det_rack_w)}x{int(det_rack_d)}xH1700 mm (4 tầng)", "unit": "Chiếc", "qty": dish_rack_qty, "note": "KT-11"},
        {"category": "Xây dựng & Quầy", "name": "Bàn Ra Đồ mặt đá (khoét 2 nồi phở)", "spec": f"L={int(det_counter_len)}x{int(det_counter_d)}xH800 (Sắt hộp 40x40 + 20x20)", "unit": "md", "qty": round(counter_linear_m, 2), "note": "KT-02 / KT-09"},
        {"category": "Xây dựng & Quầy", "name": "Hệ khung thép hộp 50x50 vách quây Quầy bếp", "spec": f"Mặt chính {int(det_counter_len)} + Mặt bên {int(det_side_len)} x H{int(ceil_h)}", "unit": "md", "qty": steel_50x50_md, "note": "KT-02 / KT-07 / KT-08"},
        {"category": "Xây dựng & Quầy", "name": "Kính cường lực vách quây Quầy bếp", "spec": "Kính trắng 8-10mm (Mặt chính + Mặt bên)", "unit": "m2", "qty": glass_m2, "note": "KT-07 / KT-08"},
        {"category": "Xây dựng & Quầy", "name": "Tấm Alu / Dán decal cam vách & cửa Quầy bếp", "spec": "Decal cam chuẩn nhận diện (tầng trên + dưới + cửa bếp)", "unit": "m2", "qty": decal_cam_m2, "note": "KT-08"},
        {"category": "Xây dựng & Quầy", "name": "Biển Menu tranh ảnh Mặt chính Quầy bếp", "spec": f"L={int(det_counter_len)} x H{int(ceil_h - 2200)}mm", "unit": "m2", "qty": menu_board_m2, "note": "KT-07"},
        {"category": "Xây dựng & Quầy", "name": "Cửa ra vào khu Bếp (gọn trong khung 50x50)", "spec": f"{int(det_door_w)}x2200 mm (dán decal cam + logo)", "unit": "Bộ", "qty": 1 if has_enclosure else 0, "note": "KT-02 / KT-08"},
        {"category": "Xây dựng & Quầy", "name": "Vách Logo thương hiệu (gỗ nan + bảng hộp đèn)", "spec": standards.brand_overrides.logo_wall_text, "unit": "Bộ", "qty": role_counts.get("LOGO_WALL", 0), "note": "KT-02"},
        {"category": "Xây dựng & Quầy", "name": "Khu WC (Bồn cầu + Lavabo + Cửa D1)", "spec": "Tường 110 + cửa mở 700 + TBVS", "unit": "Phòng", "qty": role_counts.get("WC_ZONE", 0), "note": "KT-01 / KT-02"},
        {"category": "Xây dựng & Quầy", "name": "Tường xây mới (WALL_NEW)", "spec": "Gạch / vách xây", "unit": "md", "qty": round(wall_len_m, 2), "note": "KT-02"},
        {"category": "Xây dựng & Quầy", "name": "Vách ngăn (PARTITION_NEW)", "spec": "Hệ khung thép 50x50 + vách kính", "unit": "md", "qty": round(partition_len_m, 2), "note": "KT-02"},
        {"category": "Điện (MEP)", "name": "Tủ điện tổng khu Bếp", "spec": f"MCCB 3P {elec_summary.mccb_rating_a}A - CÁP {elec_summary.feeder_cable_spec}", "unit": "Tủ", "qty": mep_counts.get("MEP_PANEL_MAIN", 0), "note": f"Tự tính: Pđặt={elec_summary.total_installed_kw:.1f}kW, Itt={elec_summary.design_current_a:.1f}A (KT-06)"},
        {"category": "Điện (MEP)", "name": "Điểm nguồn 3 pha Nồi Chan / Nồi Chần", "spec": "AT 3P-32A riêng/nồi, dây 4x6 mm2", "unit": "Điểm", "qty": mep_counts.get("MEP_3PHASE_32A", 0), "note": "KT-06"},
        {"category": "Điện (MEP)", "name": "Điểm nguồn 3 pha Nồi Xương", "spec": "AT 3P-40A, dây 4x10 mm2", "unit": "Điểm", "qty": mep_counts.get("MEP_3PHASE_40A", 0), "note": "KT-06"},
        {"category": "Điện (MEP)", "name": "Điểm nguồn 3 pha Tủ cơm", "spec": "AT 3P-50A, dây 4x10 mm2", "unit": "Điểm", "qty": mep_counts.get("MEP_3PHASE_50A", 0), "note": "KT-06"},
        {"category": "Điện (MEP)", "name": "Điểm nguồn CB riêng Máy rửa bát POSEIDON", "spec": "AT 2P-40A, dây 3x6 mm2", "unit": "Điểm", "qty": mep_counts.get("MEP_POSEIDON_CB", 0), "note": "KT-06"},
        {"category": "Điện (MEP)", "name": "Ổ cắm đôi thiết bị & khu khách", "spec": sym_outlet, "unit": "Bộ", "qty": mep_counts.get("OUTLET", 0), "note": "KT-06 (OC H400)"},
        {"category": "Nước (MEP)", "name": "Đầu cấp nước 2 vòi (kèm vòi xịt 8m)", "spec": sym_faucet, "unit": "Điểm", "qty": mep_counts.get("FAUCET_SINK", 0), "note": "KT-03"},
        {"category": "Nước (MEP)", "name": "Phễu thoát sàn & Rãnh 250x200", "spec": sym_drain, "unit": "Bộ", "qty": mep_counts.get("FLOOR_DRAIN", 0), "note": "KT-03 / KT-04"},
        {"category": "Nước (MEP)", "name": "Hố ga tách mỡ (Grease Trap)", "spec": "Inox 304 (nối rãnh 250x200 ống phi 200)", "unit": "Bộ", "qty": mep_counts.get("GREASE_TRAP", 0), "note": "KT-03"},
        {"category": "Trần – Đèn – HVAC", "name": "Đèn thả tâm bàn ăn", "spec": sym_pendant, "unit": "Bộ", "qty": mep_counts.get("LIGHT_PENDANT", 0), "note": "1 bộ / bàn (KT-05)"},
        {"category": "Trần – Đèn – HVAC", "name": "Đèn lon / Downlight", "spec": sym_downlight, "unit": "Bộ", "qty": mep_counts.get("LIGHT_DOWNLIGHT", 0), "note": "Lưới trần KT-05"},
        {"category": "Trần – Đèn – HVAC", "name": "Quạt treo tường / trần", "spec": sym_fan, "unit": "Cái", "qty": mep_counts.get("FAN_WALL", 0), "note": "KT-05"},
        {"category": "Trần – Đèn – HVAC", "name": "Quạt trần nhỏ khu bếp / ra đồ", "spec": sym_fan_ceil, "unit": "Cái", "qty": mep_counts.get("FAN_CEILING", 0), "note": "KT-05"},
        {"category": "Trần – Đèn – HVAC", "name": "Chụp hút mùi bếp/quầy", "spec": "Quạt ly tâm 1100W, AT 2P-16A dây Cu 3x2.5 (H>2000mm)", "unit": "Hệ", "qty": mep_counts.get("EXHAUST_HOOD", 0), "note": "KT-05 / KT-06"},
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
        sheets=list(SHEET_CODES_V2),
        warnings=data.warnings,
    )
    return result, scorecard
