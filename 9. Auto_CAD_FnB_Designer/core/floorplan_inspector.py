"""Architect Floorplan Inspector & Template Generator (v2.2).

Enables the primary CAD-to-Technical-Drawings workflow:
1. Generates `TEMPLATE_MAT_BANG_<PREFIX>.dxf` with ready-to-drop Atomic Equipment Blocks.
2. Inspects any architect-drawn `.dwg` or `.dxf` floorplan:
   - Recognizes standard/atomic `INSERT` blocks with exact coordinates & bounding boxes.
   - Falls back to Vietnamese `TEXT`/`MTEXT` + enclosing `LWPOLYLINE`/circle recognition for
     freehand-drawn items (e.g., "Bếp ga", "Xương", "Ra đồ", "Bàn chặt", "Kệ bát", "Thu ngân", "Bàn 4").
   - Auto-measures parametric dimensions for detail sheets KT-07..KT-12 so the architect can
     review/tweak in 10 seconds before deploying all 12 sheets + BOQ.xlsx.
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

from core.autocad_bridge import convert_dwg_to_dxf
from core.dxf_exporter import (
    _ensure_bone_pot_block,
    _ensure_cashier_block,
    _ensure_floor_wash_block,
    _ensure_gas_stove_block,
    _ensure_logo_wall_block,
    _ensure_serve_counter_block,
    _ensure_simple_atomic_block,
    _ensure_than_tai_block,
    _ensure_ultra18_block,
    _ensure_wc_block,
)
from core.schemas import BrandStandards
from core.site_parser import read_dxf_lenient
from core.tech_drawing_generator import ApprovedItem, _classify_approved_block, _render_dxf_preview_png
from core.vietnamese_font_decoder import decode_cad_text

# Text-to-role patterns for freehand architect floorplans (ordered most-specific first)
_TEXT_ROLE_PATTERNS: List[Tuple[str, Tuple[float, float], re.Pattern[str]]] = [
    ("DISHWASHER_POSEIDON", (650.0, 700.0), re.compile(r"poseidon", re.I)),
    ("DISHWASHER_ULTRA18", (1800.0, 800.0), re.compile(r"siêu\s*âm|sieu\s*am|rửa\s*bát\s*1m8|may\s*rua\s*bat", re.I)),
    ("DRYER_CABINET", (1270.0, 600.0), re.compile(r"tủ\s*sấy|tu\s*say|newsun", re.I)),
    ("FLOOR_WASH_AREA", (1200.0, 600.0), re.compile(r"rửa\s*bệt|rua\s*bet|rửa\s*bát|rua\s*bat", re.I)),
    ("GAS_STOVE", (1200.0, 700.0), re.compile(r"bếp\s*ga|bep\s*ga|bếp\s*công\s*nghiệp|bep\s*cong\s*nghiep", re.I)),
    ("BONE_POT", (750.0, 750.0), re.compile(r"nồi\s*xương|noi\s*xuong|^xương$|^xuong$", re.I)),
    ("SERVE_COUNTER", (3600.0, 900.0), re.compile(r"bàn\s*ra\s*đồ|ban\s*ra\s*do|^ra\s*đồ$|^ra\s*do$|quầy\s*phở|quay\s*pho|quầy\s*ra\s*đồ", re.I)),
    ("RICE_COOKER", (1400.0, 700.0), re.compile(r"tủ\s*cơm|tu\s*com", re.I)),
    ("CHOPPING_TABLE", (1200.0, 600.0), re.compile(r"bàn\s*chặt|ban\s*chat", re.I)),
    ("PREP_TABLE", (1500.0, 600.0), re.compile(r"bàn\s*sơ\s*chế|ban\s*so\s*che", re.I)),
    ("DISH_RACK", (1600.0, 600.0), re.compile(r"kệ\s*bát|ke\s*bat|kệ\s*úp\s*bát", re.I)),
    ("SPICE_RACK", (700.0, 700.0), re.compile(r"kệ\s*gia\s*vị|ke\s*gia\s*vi", re.I)),
    ("FREEZER", (1200.0, 650.0), re.compile(r"tủ\s*đông|tu\s*dong", re.I)),
    ("FRIDGE_KITCHEN", (650.0, 650.0), re.compile(r"tủ\s*mát|tu\s*mat", re.I)),
    ("CASHIER", (1000.0, 600.0), re.compile(r"thu\s*ngân|thu\s*ngan", re.I)),
    ("WC_ZONE", (1350.0, 1550.0), re.compile(r"^wc$|vệ\s*sinh|ve\s*sinh", re.I)),
    ("THAN_TAI", (500.0, 500.0), re.compile(r"thần\s*tài|than\s*tai", re.I)),
    ("LOGO_WALL", (150.0, 1800.0), re.compile(r"vách\s*logo|vach\s*logo", re.I)),
    ("TABLE_6", (1800.0, 1487.0), re.compile(r"bàn\s*6|ban\s*6", re.I)),
    ("TABLE_4", (1200.0, 1487.0), re.compile(r"bàn\s*4|ban\s*4", re.I)),
    ("TABLE_2", (1487.0, 700.0), re.compile(r"bàn\s*2|ban\s*2", re.I)),
]


@dataclass
class FloorplanInspectionResult:
    dxf_path: Path
    source_format: str
    preview_png_path: Optional[Path]
    items: List[ApprovedItem]
    role_counts: Dict[str, int]
    total_seats: int
    measured_params: Dict[str, float]
    site_bbox_mm: Dict[str, float]
    warnings: List[str] = field(default_factory=list)
    detection_breakdown: Dict[str, int] = field(default_factory=dict)


def _match_text_role(raw_text: str) -> Optional[Tuple[str, float, float]]:
    if not raw_text:
        return None
    raw_clean = re.sub(r"\\[A-Za-z][^;]*;|[{}]|\\P", " ", raw_text)
    raw_clean = re.sub(r"\s+", " ", raw_clean).strip()
    decoded = re.sub(r"\s+", " ", decode_cad_text(raw_text)).strip()
    for candidate in (raw_clean, decoded):
        if not candidate or len(candidate) > 48:
            continue
        for role, (dw, dd), pat in _TEXT_ROLE_PATTERNS:
            if pat.search(candidate):
                return role, dw, dd
    return None


def _extract_closed_rects(msp) -> List[Tuple[float, float, float, float, float]]:
    """Return list of (min_x, min_y, max_x, max_y, area) for closed polylines in furniture/equipment scale."""
    rects: List[Tuple[float, float, float, float, float]] = []
    for ent in msp.query("LWPOLYLINE"):
        try:
            pts = [(float(p[0]), float(p[1])) for p in ent.get_points("xy")]
            if len(pts) < 4:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            w = max(xs) - min(xs)
            h = max(ys) - min(ys)
            if 300.0 <= w <= 6500.0 and 300.0 <= h <= 6500.0:
                area = w * h
                if area <= 12_000_000.0:
                    rects.append((min(xs), min(ys), max(xs), max(ys), area))
        except Exception:
            continue
    # Sort smallest area first so we pick the tightest enclosing equipment box
    rects.sort(key=lambda r: r[4])
    return rects


def detect_items_hybrid(
    doc: ezdxf.document.Drawing,
    standards: BrandStandards,
) -> Tuple[List[ApprovedItem], List[str], Dict[str, int]]:
    """Detect equipment & furniture using BOTH Block INSERTs (primary) and Vietnamese TEXT + Box (fallback)."""
    msp = doc.modelspace()
    cache = ezdxf_bbox.Cache()
    items: List[ApprovedItem] = []
    warnings: List[str] = []
    from_blocks = 0
    from_text = 0

    # 1. Primary pass: Block INSERTs
    for ent in msp.query("INSERT"):
        bname = ent.dxf.name
        layer = ent.dxf.get("layer", "0")
        role = _classify_approved_block(bname, standards)
        if role == "ARCH_DOOR_GLASS":
            continue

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
            # Ignore titleblocks / tiny symbols; warn only on medium/large unknown blocks
            if max(w_mm, d_mm) >= 350.0 and "khung" not in bname.lower():
                warnings.append(
                    f"Block lạ '{bname}' (layer '{layer}', {w_mm:.0f}x{d_mm:.0f}mm) tại ({cx:.0f}, {cy:.0f})"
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
        from_blocks += 1

    # 2. Fallback pass: Vietnamese TEXT / MTEXT + tightest enclosing LWPOLYLINE rectangle
    rects = _extract_closed_rects(msp)

    def _already_covered(role: str, tx: float, ty: float) -> bool:
        for it in items:
            if it.role == role and math.hypot(it.cx - tx, it.cy - ty) < max(650.0, max(it.w_mm, it.d_mm) * 0.6):
                return True
        return False

    for ent in list(msp.query("TEXT")) + list(msp.query("MTEXT")):
        try:
            raw = ent.dxf.text if ent.dxftype() == "TEXT" else ent.text
            matched = _match_text_role(raw)
            if not matched:
                continue
            role, def_w, def_d = matched
            ins = ent.dxf.insert
            tx, ty = float(ins.x), float(ins.y)
            if _already_covered(role, tx, ty):
                continue

            # Find tightest enclosing polyline box around (tx, ty)
            box_w, box_d = def_w, def_d
            cx, cy = tx, ty
            for rx1, ry1, rx2, ry2, _ in rects:
                if rx1 - 80.0 <= tx <= rx2 + 80.0 and ry1 - 80.0 <= ty <= ry2 + 80.0:
                    box_w = round(rx2 - rx1, 1)
                    box_d = round(ry2 - ry1, 1)
                    cx = round(0.5 * (rx1 + rx2), 1)
                    cy = round(0.5 * (ry1 + ry2), 1)
                    break

            seats = 4 if role == "TABLE_4" else (2 if role == "TABLE_2" else (6 if role == "TABLE_6" else 0))
            items.append(
                ApprovedItem(
                    role=role,
                    block_name=role,
                    x=cx,
                    y=cy,
                    cx=cx,
                    cy=cy,
                    rotation_deg=0.0,
                    w_mm=box_w,
                    d_mm=box_d,
                    seats=seats,
                    layer=ent.dxf.get("layer", "TEXT"),
                )
            )
            from_text += 1
        except Exception:
            continue

    return items, warnings, {"from_blocks": from_blocks, "from_text": from_text}


def inspect_architect_floorplan(
    filename: str,
    raw_bytes: bytes,
    standards: BrandStandards,
    work_dir: Path,
) -> FloorplanInspectionResult:
    """Convert .dwg if needed, detect blocks & freehand labels, measure fabrication dims & render PNG."""
    work_dir = Path(work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(filename).suffix.lower()

    if ext == ".dwg":
        src_dwg = work_dir / "architect_input.dwg"
        src_dwg.write_bytes(raw_bytes)
        dxf_path = work_dir / "architect_input.dxf"
        convert_dwg_to_dxf(src_dwg, dxf_path)
        source_format = "AutoCAD .dwg (đã chuyển đổi R2018)"
    elif ext == ".dxf":
        dxf_path = work_dir / "architect_input.dxf"
        dxf_path.write_bytes(raw_bytes)
        source_format = "AutoCAD .dxf"
    else:
        raise ValueError("Chỉ hỗ trợ file mặt bằng AutoCAD định dạng .dwg hoặc .dxf.")

    doc, _ = read_dxf_lenient(dxf_path)
    items, warnings, breakdown = detect_items_hybrid(doc, standards)
    role_counts = dict(Counter(it.role for it in items))
    total_seats = sum(it.seats for it in items)

    # Overall drawing extents
    msp = doc.modelspace()
    min_x = min_y = 0.0
    max_x, max_y = 6000.0, 12000.0
    try:
        ext_all = ezdxf_bbox.extents(msp, fast=True)
        if ext_all.has_data:
            min_x, min_y = float(ext_all.extmin.x), float(ext_all.extmin.y)
            max_x, max_y = float(ext_all.extmax.x), float(ext_all.extmax.y)
    except Exception:
        pass

    counters = [it for it in items if it.role in ("SERVE_COUNTER", "PHO_COUNTER", "COMBINED_KITCHEN_COUNTER")]
    hot_items = [it for it in items if it.role in ("GAS_STOVE", "BONE_POT")]
    chops = [it for it in items if it.role in ("CHOPPING_TABLE", "PREP_TABLE")]
    racks = [it for it in items if it.role == "DISH_RACK"]
    cashiers = [it for it in items if it.role == "CASHIER"]

    det_counter_len = max((max(c.w_mm, c.d_mm) for c in counters), default=3600.0)
    det_counter_len = max(1800.0, min(6000.0, round(det_counter_len, 0)))
    det_counter_d = min((min(c.w_mm, c.d_mm) for c in counters), default=900.0)
    det_counter_d = max(750.0, min(1100.0, round(det_counter_d, 0)))

    kit_enc = counters + hot_items
    if kit_enc:
        ex1 = min(it.cx - it.w_mm / 2.0 for it in kit_enc)
        ex2 = max(it.cx + it.w_mm / 2.0 for it in kit_enc)
        ey1 = min(it.cy - it.d_mm / 2.0 for it in kit_enc)
        ey2 = max(it.cy + it.d_mm / 2.0 for it in kit_enc)
        sx, sy = ex2 - ex1 + 100.0, ey2 - ey1 + 100.0
        det_side_len = sx if abs(sy - det_counter_len) < abs(sx - det_counter_len) else sy
        det_side_len = max(1800.0, min(5500.0, round(det_side_len, 0)))
    else:
        det_side_len = 3600.0

    det_door_w = 1200.0 if det_side_len >= 2200.0 else 900.0
    det_chop_w = max((max(c.w_mm, c.d_mm) for c in chops), default=1200.0)
    det_chop_d = min((min(c.w_mm, c.d_mm) for c in chops), default=600.0)
    det_rack_w = max((max(r.w_mm, r.d_mm) for r in racks), default=1600.0)
    det_rack_d = min((min(r.w_mm, r.d_mm) for r in racks), default=600.0)
    det_cash_w = max((max(c.w_mm, c.d_mm) for c in cashiers), default=1000.0)
    det_cash_d = min((min(c.w_mm, c.d_mm) for c in cashiers), default=600.0)

    measured_params = {
        "counter_len_mm": float(round(det_counter_len, 0)),
        "counter_depth_mm": float(round(det_counter_d, 0)),
        "side_len_mm": float(round(det_side_len, 0)),
        "kitchen_door_w_mm": float(round(det_door_w, 0)),
        "ceiling_height_mm": 3100.0,
        "chopping_w_mm": float(round(max(800.0, min(2400.0, det_chop_w)), 0)),
        "chopping_d_mm": float(round(max(500.0, min(900.0, det_chop_d)), 0)),
        "dish_rack_w_mm": float(round(max(1000.0, min(2400.0, det_rack_w)), 0)),
        "dish_rack_d_mm": float(round(max(450.0, min(800.0, det_rack_d)), 0)),
        "cashier_w_mm": float(round(max(800.0, min(1600.0, det_cash_w)), 0)),
        "cashier_d_mm": float(round(max(500.0, min(800.0, det_cash_d)), 0)),
    }

    preview_png = work_dir / "architect_input_preview.png"
    rendered = _render_dxf_preview_png(dxf_path, preview_png, dpi=140)

    return FloorplanInspectionResult(
        dxf_path=dxf_path,
        source_format=source_format,
        preview_png_path=rendered,
        items=items,
        role_counts=role_counts,
        total_seats=total_seats,
        measured_params=measured_params,
        site_bbox_mm={
            "width_mm": round(max_x - min_x, 0),
            "depth_mm": round(max_y - min_y, 0),
        },
        warnings=warnings,
        detection_breakdown=breakdown,
    )


def create_floorplan_template_dxf(
    output_dxf: Path,
    standards: BrandStandards,
    master_blocks_dxf: Optional[Path] = None,
) -> Path:
    """Create a clean, ready-to-use `TEMPLATE_MAT_BANG.dxf` with all Atomic Equipment Blocks on the side."""
    output_dxf = Path(output_dxf).resolve()
    output_dxf.parent.mkdir(parents=True, exist_ok=True)

    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # mm
    if "Standard" in doc.styles:
        doc.styles.get("Standard").dxf.font = "arial.ttf"

    for lname, aci in [
        ("Tuong", 7),
        ("WALL_NEW", 1),
        ("PARTITION_NEW", 4),
        ("NOITHAT", 30),
        ("AP_CUA", 3),
        ("DIM", 8),
        ("TEXT", 7),
    ]:
        if lname not in doc.layers:
            doc.layers.add(lname, color=aci)

    imported: set[str] = set()
    if master_blocks_dxf and master_blocks_dxf.is_file():
        try:
            src = ezdxf.readfile(str(master_blocks_dxf))
            imp = Importer(src, doc)
            for bname in ("bàn 4", "Bàn 2", "bonc", "lavabo", "D1_plan", "D2-Slide_plan", "S1_plan"):
                if bname in src.blocks:
                    imp.import_block(bname)
                    imported.add(bname)
            imp.finalize()
        except Exception:
            pass

    msp = doc.modelspace()
    # Starter sample shop room on left (6000 x 12000 mm)
    msp.add_lwpolyline([(0, 0), (6000, 0), (6000, 12000), (0, 12000)], close=True, dxfattribs={"layer": "Tuong"})
    msp.add_mtext(
        "KHU VỰC VẼ MẶT BẰNG CÔNG NĂNG\\P(Copy tường hiện trạng vào đây — kể cả tường xéo/chữ L — rồi kéo thả Block chuẩn bên phải vào vị trí)",
        dxfattribs={"layer": "TEXT", "char_height": 180.0, "insert": (200.0, 12650.0)},
    )

    # Ready-to-drag Atomic Equipment Block palette on the right (x >= 7500)
    msp.add_mtext(
        f"THƯ VIỆN BLOCK CHUẨN — {standards.brand_overrides.title_block_brand_text}\\P(Copy/Move trực tiếp các Block bên dưới vào mặt bằng, KHÔNG Explode để phần mềm nhận diện 100%)",
        dxfattribs={"layer": "TEXT", "char_height": 180.0, "insert": (7500.0, 12650.0)},
    )

    palette_defs = [
        ("SERVE_COUNTER", _ensure_serve_counter_block(doc, 3600.0, 900.0, "NOITHAT", "FACING_FRONT", "RIGHT"), 9300.0, 11400.0, "Bàn Ra Đồ (3600x900)"),
        ("GAS_STOVE", _ensure_gas_stove_block(doc, 1200.0, 700.0, "NOITHAT"), 8100.0, 9800.0, "Bếp Ga CN 2 họng"),
        ("BONE_POT", _ensure_bone_pot_block(doc, 750.0, 750.0, "NOITHAT"), 9600.0, 9800.0, "Nồi Xương"),
        ("CHOPPING_TABLE", _ensure_simple_atomic_block(doc, "CHOPPING_TABLE", 1200.0, 600.0, "NOITHAT", "Bàn chặt"), 11100.0, 9800.0, "Bàn Chặt Xương"),
        ("DISH_RACK", _ensure_simple_atomic_block(doc, "DISH_RACK", 1600.0, 600.0, "NOITHAT", "Kệ bát"), 8300.0, 8200.0, "Kệ Bát (1600x600)"),
        ("FREEZER", _ensure_simple_atomic_block(doc, "FREEZER", 1200.0, 650.0, "NOITHAT", "Tủ đông", 30.0), 10200.0, 8200.0, "Tủ Đông"),
        ("FRIDGE_KITCHEN", _ensure_simple_atomic_block(doc, "FRIDGE_KITCHEN", 650.0, 650.0, "NOITHAT", "Tủ mát", 30.0), 11600.0, 8200.0, "Tủ Mát Bếp"),
        ("CASHIER", _ensure_cashier_block(doc, 1000.0, 600.0, "NOITHAT"), 8000.0, 6600.0, "Bàn Thu Ngân"),
        ("DRINK_FRIDGE", _ensure_simple_atomic_block(doc, "DRINK_FRIDGE", 700.0, 650.0, "NOITHAT", "Tủ mát\nnước", 30.0), 9400.0, 6600.0, "Tủ Mát Nước"),
        ("THAN_TAI", _ensure_than_tai_block(doc, 500.0, 500.0, "NOITHAT"), 10600.0, 6600.0, "Bàn Thần Tài"),
        ("RICE_COOKER", _ensure_simple_atomic_block(doc, "RICE_COOKER", 1400.0, 700.0, "NOITHAT", "Tủ cơm", 35.0), 12000.0, 6600.0, "Tủ Cơm"),
        ("DISHWASHER_POSEIDON", _ensure_simple_atomic_block(doc, "DISHWASHER_POSEIDON", 650.0, 700.0, "NOITHAT", "Máy rửa bát\nPOSEIDON", 55.0), 8000.0, 4800.0, "Máy Rửa POSEIDON"),
        ("FLOOR_WASH_AREA", _ensure_floor_wash_block(doc, 1200.0, 600.0, "NOITHAT"), 9600.0, 4800.0, "Rửa Bệt"),
        ("DISHWASHER_ULTRA18", _ensure_ultra18_block(doc, 1800.0, 800.0, "NOITHAT"), 11700.0, 4800.0, "Máy Siêu Âm 1m8"),
        ("WC_ZONE", _ensure_wc_block(doc, 1350.0, 1550.0, "NOITHAT", toilet_blk="bonc" if "bonc" in imported else None, lavabo_blk="lavabo" if "lavabo" in imported else None), 8200.0, 2600.0, "Phòng WC"),
        ("LOGO_WALL", _ensure_logo_wall_block(doc, 150.0, 1800.0, standards.brand_overrides.logo_wall_text), 9800.0, 2600.0, "Vách Logo"),
    ]
    for _, bname, bx, by, caption in palette_defs:
        msp.add_blockref(bname, (bx, by), dxfattribs={"layer": "NOITHAT"})
        msp.add_mtext(caption, dxfattribs={"layer": "TEXT", "char_height": 110.0, "attachment_point": 5, "insert": (bx, by - 950.0)})

    # Dining tables from master_blocks if present
    if "bàn 4" in imported:
        msp.add_blockref("bàn 4", (11200.0, 2600.0), dxfattribs={"layer": "NOITHAT"})
        msp.add_mtext("Bàn 4 chỗ", dxfattribs={"layer": "TEXT", "char_height": 110.0, "attachment_point": 5, "insert": (11200.0, 1650.0)})
    if "Bàn 2" in imported:
        msp.add_blockref("Bàn 2", (12800.0, 2600.0), dxfattribs={"layer": "NOITHAT"})
        msp.add_mtext("Bàn 2 chỗ", dxfattribs={"layer": "TEXT", "char_height": 110.0, "attachment_point": 5, "insert": (12800.0, 1650.0)})

    doc.saveas(str(output_dxf))
    return output_dxf
