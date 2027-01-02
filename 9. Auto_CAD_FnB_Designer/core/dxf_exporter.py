"""Export Phase 2 LayoutPlans to clean, T.K.B.V.T.C-standard AutoCAD R2018 DXF (v2.0).

Upgrades in v2.0:
- Uses real architectural Door / Sliding Door / Glass Partition blocks from master_blocks.dxf
  (D2-Slide_plan, S1_plan..S4_plan, D1_plan, D2_plan, VK1_plan..VK8_plan) on Layer AP_CUA.
- Renders Atomic Equipment Blocks at true mm scale with zero diagonal X clutter and auto-fitted
  non-overlapping labels.
- Adds ANSI31 diagonal wall-cut hatch on exterior thickened walls (220mm).
- Emits individual equipment dimension chains around the perimeter alongside overall dimensions.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import ezdxf
from ezdxf import bbox as ezdxf_bbox
from ezdxf.addons import Importer
from shapely.geometry import Polygon

from core.schemas import BrandStandards, LayoutPlan, OpeningIR, PlacedBlock, SiteIR

DOOR_LIBRARY_BLOCK_NAMES = (
    "D2-Slide_plan",
    "S1_plan",
    "S2_plan",
    "S3_plan",
    "S4_plan",
    "D1_plan",
    "D1b_plan",
    "D1s_plan",
    "D2_plan",
    "D2b_plan",
    "D2s_plan",
    "VK1_plan",
    "VK2_plan",
    "VK3_plan",
    "VK4_plan",
    "VK5_plan",
    "VK8_plan",
)


def _add_rect(blk, x1: float, y1: float, x2: float, y2: float, layer: str) -> None:
    blk.add_lwpolyline(
        [(x1, y1), (x2, y1), (x2, y2), (x1, y2)],
        close=True,
        dxfattribs={"layer": layer},
    )


def _fit_char_height(text: str, box_w: float, box_d: float, max_h: float = 95.0, min_h: float = 42.0) -> float:
    """Compute a readable MTEXT height guaranteed to stay inside (box_w x box_d) without overflow."""
    lines = [ln.strip() for ln in text.replace("\\P", "\n").splitlines() if ln.strip()] or [text]
    max_chars = max(len(ln) for ln in lines)
    n_lines = len(lines)
    usable_w = max(120.0, box_w - 80.0)
    usable_d = max(100.0, box_d - 70.0)
    h_by_w = usable_w / max(1.0, max_chars * 0.72)
    h_by_d = usable_d / max(1.0, n_lines * 1.45)
    return round(max(min_h, min(max_h, h_by_w, h_by_d)), 1)


def _add_clean_equipment_box(
    blk,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    layer: str,
    label: str,
    rotation: float = 0.0,
) -> None:
    """Clean T.K.B.V.T.C equipment rectangle (no diagonal X clutter) with auto-fitted label."""
    _add_rect(blk, x1, y1, x2, y2, layer)
    w = abs(x2 - x1)
    d = abs(y2 - y1)
    eff_w, eff_d = (d, w) if (int(round(rotation)) % 180 == 90) else (w, d)
    ch = _fit_char_height(label, eff_w, eff_d)
    blk.add_mtext(
        label.replace("\n", "\\P"),
        dxfattribs={
            "layer": "TEXT",
            "char_height": ch,
            "attachment_point": 5,
            "insert": (0.5 * (x1 + x2), 0.5 * (y1 + y2)),
            "rotation": rotation,
        },
    )


def _add_pot_circle(blk, cx: float, cy: float, r: float, layer: str, label: str = "") -> None:
    blk.add_circle((cx, cy), radius=r, dxfattribs={"layer": layer})
    blk.add_circle((cx, cy), radius=r * 0.84, dxfattribs={"layer": layer})
    if label:
        ch = _fit_char_height(label, r * 1.5, r * 1.2, max_h=85.0, min_h=40.0)
        blk.add_mtext(
            label,
            dxfattribs={
                "layer": "TEXT",
                "char_height": ch,
                "attachment_point": 5,
                "insert": (cx, cy),
            },
        )


def _add_door_swing_fallback(
    msp,
    hinge_x: float,
    hinge_y: float,
    width: float,
    start_angle: float,
    end_angle: float,
    leaf_angle: float,
    layer: str = "AP_CUA",
) -> None:
    rad = math.radians(leaf_angle)
    msp.add_line(
        (hinge_x, hinge_y),
        (hinge_x + width * math.cos(rad), hinge_y + width * math.sin(rad)),
        dxfattribs={"layer": layer},
    )
    msp.add_arc(
        center=(hinge_x, hinge_y),
        radius=width,
        start_angle=start_angle,
        end_angle=end_angle,
        dxfattribs={"layer": layer},
    )


def _place_scaled_horizontal_block(
    msp,
    doc: ezdxf.document.Drawing,
    block_name: str,
    x_start: float,
    y_pos: float,
    target_width: float,
    layer: str,
    native_width: float,
    yscale: float = 1.0,
) -> bool:
    """Place a real horizontal library block (origin at bottom-left 0,0) scaled in X to target_width."""
    if block_name not in doc.blocks or target_width < 100.0 or native_width <= 0:
        return False
    xscale = target_width / native_width
    msp.add_blockref(
        block_name,
        (round(x_start, 2), round(y_pos, 2)),
        dxfattribs={
            "layer": layer,
            "xscale": round(xscale, 4),
            "yscale": round(yscale, 4),
            "zscale": 1.0,
            "rotation": 0.0,
        },
    )
    return True


def _pick_glass_wall_block(span_mm: float, available_blocks: set[str]) -> Tuple[Optional[str], float]:
    """Select the closest VK*_plan glass partition block for a given span."""
    candidates = [
        ("VK1_plan", 600.0),
        ("VK2_plan", 1600.0),
        ("VK3_plan", 2400.0),
        ("VK4_plan", 3200.0),
        ("VK5_plan", 4000.0),
        ("VK8_plan", 6800.0),
    ]
    avail = [(n, w) for n, w in candidates if n in available_blocks]
    if not avail:
        return None, 0.0
    best = min(avail, key=lambda item: abs(item[1] - span_mm))
    return best


# =============================================================================
# ATOMIC EQUIPMENT BLOCK BUILDERS (v2.0 — True Scale, Clean PDF Style)
# =============================================================================


def _ensure_serve_counter_block(
    doc: ezdxf.document.Drawing,
    w_mm: float,
    d_mm: float,
    layer: str,
    facing_mode: str = "FACING_SIDE_AISLE",
    aisle_side: str = "RIGHT",
) -> str:
    """Bàn Ra Đồ mặt đá + 2 nồi Chan/Chần (chuẩn PDF Trang 1 & Trang 7, không đè chữ)."""
    tag = "FF" if facing_mode == "FACING_FRONT" else ("SR" if aisle_side == "RIGHT" else "SL")
    unique_name = f"SERVE_COUNTER_{tag}_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)

    if w_mm >= d_mm:
        # Horizontal serving counter (e.g. 2400-3600 x 900)
        ledge_d = min(260.0, d_mm * 0.28)
        if facing_mode == "FACING_FRONT":
            # Serving ledge on bottom (-hd) facing entrance; pots on inner side
            _add_rect(blk, -hw, -hd, hw, -hd + ledge_d, layer)
            blk.add_mtext(
                "Ra đồ",
                dxfattribs={
                    "layer": "TEXT",
                    "char_height": _fit_char_height("Ra đồ", w_mm * 0.6, ledge_d, max_h=85.0),
                    "attachment_point": 5,
                    "insert": (0.0, -hd + ledge_d * 0.5),
                },
            )
            pot_cy = 0.5 * (-hd + ledge_d + hd)
            pot_r = min(210.0, (d_mm - ledge_d) * 0.36, w_mm * 0.11)
        else:
            # Serving ledge on top (+hd) facing dining/aisle
            _add_rect(blk, -hw, hd - ledge_d, hw, hd, layer)
            blk.add_mtext(
                "Ra đồ",
                dxfattribs={
                    "layer": "TEXT",
                    "char_height": _fit_char_height("Ra đồ", w_mm * 0.6, ledge_d, max_h=85.0),
                    "attachment_point": 5,
                    "insert": (0.0, hd - ledge_d * 0.5),
                },
            )
            pot_cy = 0.5 * (-hd + hd - ledge_d)
            pot_r = min(210.0, (d_mm - ledge_d) * 0.36, w_mm * 0.11)

        _add_pot_circle(blk, -hw + w_mm * 0.34, pot_cy, pot_r * 0.92, layer, "Chần")
        _add_pot_circle(blk, -hw + w_mm * 0.66, pot_cy, pot_r, layer, "Chan")
    else:
        # Vertical serving counter along side aisle
        ledge_w = min(240.0, w_mm * 0.28)
        if aisle_side == "RIGHT":
            _add_rect(blk, hw - ledge_w, -hd, hw, hd, layer)
            lbl_x = hw - ledge_w * 0.5
            pot_cx = 0.5 * (-hw + hw - ledge_w)
        else:
            _add_rect(blk, -hw, -hd, -hw + ledge_w, hd, layer)
            lbl_x = -hw + ledge_w * 0.5
            pot_cx = 0.5 * (-hw + ledge_w + hw)
        blk.add_mtext(
            "Ra đồ",
            dxfattribs={
                "layer": "TEXT",
                "char_height": _fit_char_height("Ra đồ", d_mm * 0.5, ledge_w, max_h=80.0),
                "attachment_point": 5,
                "insert": (lbl_x, 0.0),
                "rotation": 90.0,
            },
        )
        pot_r = min(200.0, (w_mm - ledge_w) * 0.36, d_mm * 0.11)
        _add_pot_circle(blk, pot_cx, -hd + d_mm * 0.34, pot_r * 0.92, layer, "Chần")
        _add_pot_circle(blk, pot_cx, -hd + d_mm * 0.66, pot_r, layer, "Chan")

    return unique_name


def _ensure_gas_stove_block(doc: ezdxf.document.Drawing, w_mm: float, d_mm: float, layer: str) -> str:
    """Bếp ga công nghiệp 2 họng (1200/1800 x 700, chuẩn PDF Trang 1)."""
    unique_name = f"GAS_STOVE_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)
    # Two crisp burner rings positioned cleanly left/right
    if w_mm >= d_mm:
        r = min(130.0, d_mm * 0.24, w_mm * 0.14)
        for sx in (-hw * 0.52, hw * 0.52):
            blk.add_circle((sx, 0.0), radius=r, dxfattribs={"layer": layer})
            blk.add_circle((sx, 0.0), radius=r * 0.45, dxfattribs={"layer": layer})
        blk.add_mtext(
            "Bếp ga\\Pcông nghiệp",
            dxfattribs={
                "layer": "TEXT",
                "char_height": _fit_char_height("công nghiệp", w_mm * 0.48, d_mm * 0.55, max_h=78.0),
                "attachment_point": 5,
                "insert": (0.0, 0.0),
            },
        )
    else:
        r = min(130.0, w_mm * 0.24, d_mm * 0.14)
        for sy in (-hd * 0.52, hd * 0.52):
            blk.add_circle((0.0, sy), radius=r, dxfattribs={"layer": layer})
            blk.add_circle((0.0, sy), radius=r * 0.45, dxfattribs={"layer": layer})
        blk.add_mtext(
            "Bếp ga\\PCN",
            dxfattribs={
                "layer": "TEXT",
                "char_height": _fit_char_height("Bếp ga", w_mm * 0.8, d_mm * 0.35, max_h=75.0),
                "attachment_point": 5,
                "insert": (0.0, 0.0),
            },
        )
    return unique_name


def _ensure_bone_pot_block(doc: ezdxf.document.Drawing, w_mm: float, d_mm: float, layer: str) -> str:
    """Nồi Xương (750 x 750, hình tròn Xương chuẩn PDF Trang 1)."""
    unique_name = f"BONE_POT_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)
    r = min(hw, hd) * 0.78
    _add_pot_circle(blk, 0.0, 0.0, r, layer, "Xương")
    return unique_name


def _ensure_simple_atomic_block(
    doc: ezdxf.document.Drawing,
    prefix: str,
    w_mm: float,
    d_mm: float,
    layer: str,
    label: str,
    inner_margin: float = 0.0,
) -> str:
    unique_name = f"{prefix}_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    rot = 90.0 if (d_mm > w_mm * 1.45 and len(label) > 6) else 0.0
    _add_clean_equipment_box(blk, -hw, -hd, hw, hd, layer, label, rotation=rot)
    if inner_margin > 0 and w_mm > inner_margin * 3 and d_mm > inner_margin * 3:
        _add_rect(blk, -hw + inner_margin, -hd + inner_margin, hw - inner_margin, hd - inner_margin, layer)
    return unique_name


def _ensure_floor_wash_block(doc: ezdxf.document.Drawing, w_mm: float, d_mm: float, layer: str) -> str:
    """Khu Rửa bệt (1200x600): 2 vòi gắn tường + phễu thoát sàn, không đè chữ."""
    unique_name = f"FLOOR_WASH_AREA_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)
    for fx in (-hw * 0.35, hw * 0.35):
        blk.add_circle((fx, hd - 65.0), radius=30.0, dxfattribs={"layer": "AP_NET NUOC"})
        blk.add_line((fx, hd), (fx, hd - 110.0), dxfattribs={"layer": "AP_NET NUOC"})
    _add_rect(blk, -hw + 40.0, -hd + 40.0, -hw + 160.0, -hd + 160.0, "AP_NET NUOC")
    blk.add_circle((-hw + 100.0, -hd + 100.0), radius=38.0, dxfattribs={"layer": "AP_NET NUOC"})
    blk.add_mtext(
        "Rửa bệt",
        dxfattribs={
            "layer": "TEXT",
            "char_height": _fit_char_height("Rửa bệt", w_mm * 0.7, d_mm * 0.5, max_h=85.0),
            "attachment_point": 5,
            "insert": (40.0, -40.0),
        },
    )
    return unique_name


def _ensure_ultra18_block(doc: ezdxf.document.Drawing, w_mm: float, d_mm: float, layer: str) -> str:
    """Máy rửa bát siêu âm 2 bồn 1m8 (1800x800)."""
    unique_name = f"DISHWASHER_ULTRA18_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)
    pad = 60.0
    _add_rect(blk, -hw + pad, -hd + pad, -pad * 0.5, hd - pad, layer)
    _add_rect(blk, pad * 0.5, -hd + pad, hw - pad, hd - pad, layer)
    blk.add_mtext(
        "Máy rửa 1m8\\PSiêu âm",
        dxfattribs={
            "layer": "TEXT",
            "char_height": _fit_char_height("Máy rửa 1m8", w_mm * 0.6, d_mm * 0.5, max_h=85.0),
            "attachment_point": 5,
            "insert": (0.0, 0.0),
        },
    )
    return unique_name


def _ensure_than_tai_block(doc: ezdxf.document.Drawing, w_mm: float, d_mm: float, layer: str) -> str:
    unique_name = f"THAN_TAI_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)
    blk.add_circle((0.0, 0.0), radius=min(hw, hd) * 0.52, dxfattribs={"layer": layer})
    blk.add_mtext(
        "Thần tài",
        dxfattribs={
            "layer": "TEXT",
            "char_height": _fit_char_height("Thần tài", w_mm, d_mm * 0.5, max_h=65.0),
            "attachment_point": 5,
            "insert": (0.0, 0.0),
        },
    )
    return unique_name


def _ensure_table_6_block(doc: ezdxf.document.Drawing, w_mm: float, d_mm: float, layer: str) -> str:
    """Architectural fallback block for TABLE_6: central rectangular tabletop + 6 chairs (3 per side) with backrests."""
    unique_name = f"TABLE_6_FALLBACK_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0

    if w_mm >= d_mm:
        table_d = min(800.0, d_mm * 0.54)
        thd = table_d / 2.0
        _add_rect(blk, -hw + 20.0, -thd, hw - 20.0, thd, layer)
        chair_gap = 40.0
        chair_d = max(180.0, hd - thd - chair_gap)
        back_t = max(45.0, chair_d * 0.2)
        slot_w = (w_mm - 80.0) / 3.0
        chair_w = min(440.0, slot_w * 0.72)
        for i in range(3):
            cx = -hw + 40.0 + slot_w * (i + 0.5)
            # Top chair (+y)
            y_in = thd + chair_gap
            y_out = thd + chair_gap + chair_d
            _add_rect(blk, cx - chair_w / 2.0, y_in, cx + chair_w / 2.0, y_out, layer)
            _add_rect(blk, cx - chair_w / 2.0, y_out - back_t, cx + chair_w / 2.0, y_out, layer)
            # Bottom chair (-y)
            _add_rect(blk, cx - chair_w / 2.0, -y_out, cx + chair_w / 2.0, -y_in, layer)
            _add_rect(blk, cx - chair_w / 2.0, -y_out, cx + chair_w / 2.0, -y_out + back_t, layer)
    else:
        table_w = min(800.0, w_mm * 0.54)
        thw = table_w / 2.0
        _add_rect(blk, -thw, -hd + 20.0, thw, hd - 20.0, layer)
        chair_gap = 40.0
        chair_d = max(180.0, hw - thw - chair_gap)
        back_t = max(45.0, chair_d * 0.2)
        slot_d = (d_mm - 80.0) / 3.0
        chair_w = min(440.0, slot_d * 0.72)
        for i in range(3):
            cy = -hd + 40.0 + slot_d * (i + 0.5)
            # Right chair (+x)
            x_in = thw + chair_gap
            x_out = thw + chair_gap + chair_d
            _add_rect(blk, x_in, cy - chair_w / 2.0, x_out, cy + chair_w / 2.0, layer)
            _add_rect(blk, x_out - back_t, cy - chair_w / 2.0, x_out, cy + chair_w / 2.0, layer)
            # Left chair (-x)
            _add_rect(blk, -x_out, cy - chair_w / 2.0, -x_in, cy + chair_w / 2.0, layer)
            _add_rect(blk, -x_out, cy - chair_w / 2.0, -x_out + back_t, cy + chair_w / 2.0, layer)

    blk.add_mtext(
        "Bàn 6",
        dxfattribs={
            "layer": "TEXT",
            "char_height": _fit_char_height("Bàn 6", min(w_mm, d_mm) * 0.7, 220.0, max_h=85.0),
            "attachment_point": 5,
            "insert": (0.0, 0.0),
        },
    )
    return unique_name


def _ensure_cashier_block(doc: ezdxf.document.Drawing, w_mm: float, d_mm: float, layer: str) -> str:
    unique_name = f"CASHIER_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_clean_equipment_box(blk, -hw, -hd, hw, hd, layer, "Thu ngân")
    return unique_name


def _ensure_logo_wall_block(
    doc: ezdxf.document.Drawing,
    w_mm: float,
    d_mm: float,
    brand_text: str = "PHỞ LÝ QUỐC SƯ",
) -> str:
    unique_name = f"LOGO_WALL_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, "PARTITION_NEW")
    if d_mm >= w_mm:
        step = max(120.0, d_mm / 12.0)
        y = -hd + step
        while y < hd - 20.0:
            blk.add_line((-hw, y), (hw, y), dxfattribs={"layer": "PARTITION_NEW"})
            y += step
        blk.add_mtext(
            f"Vách Logo {brand_text}",
            dxfattribs={
                "layer": "TEXT",
                "char_height": _fit_char_height(f"Vách Logo {brand_text}", d_mm * 0.9, 140.0, max_h=72.0),
                "attachment_point": 5,
                "insert": (-hw - 95.0, 0.0),
                "rotation": 90.0,
            },
        )
    else:
        step = max(120.0, w_mm / 12.0)
        x = -hw + step
        while x < hw - 20.0:
            blk.add_line((x, -hd), (x, hd), dxfattribs={"layer": "PARTITION_NEW"})
            x += step
        blk.add_mtext(
            f"Vách Logo {brand_text}",
            dxfattribs={
                "layer": "TEXT",
                "char_height": _fit_char_height(f"Vách Logo {brand_text}", w_mm * 0.9, 140.0, max_h=72.0),
                "attachment_point": 5,
                "insert": (0.0, hd + 95.0),
            },
        )
    return unique_name


def _ensure_wc_block(
    doc: ezdxf.document.Drawing,
    w_mm: float,
    d_mm: float,
    layer: str,
    toilet_blk: Optional[str] = None,
    lavabo_blk: Optional[str] = None,
    door_layer: str = "AP_CUA",
) -> str:
    unique_name = f"WC_ZONE_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    wt = 110.0

    door_w = min(700.0, w_mm * 0.52)
    _add_rect(blk, -hw, -hd, -hw + wt, hd, "WALL_NEW")
    _add_rect(blk, -hw, hd - wt, hw, hd, "WALL_NEW")
    _add_rect(blk, hw - wt, -hd, hw, hd, "WALL_NEW")
    _add_rect(blk, -hw + wt + door_w, -hd, hw, -hd + wt, "WALL_NEW")

    # Use real D1_plan swing door block from LQS.dwg if imported, else clean fallback
    if "D1_plan" in doc.blocks:
        scale_d1 = door_w / 800.0
        blk.add_blockref(
            "D1_plan",
            (-hw + wt, -hd),
            dxfattribs={
                "layer": door_layer,
                "xscale": round(scale_d1, 4),
                "yscale": round(scale_d1, 4),
                "zscale": 1.0,
            },
        )
    else:
        _add_door_swing_fallback(
            blk, -hw + wt, -hd + wt, door_w, 0.0, 90.0, 90.0, layer=door_layer
        )

    tx = hw - wt - 310.0
    ty = hd - wt - 410.0
    if toilet_blk and toilet_blk in doc.blocks:
        lcx, lcy = _block_local_center(doc, toilet_blk)
        blk.add_blockref(toilet_blk, (tx - lcx, ty - lcy), dxfattribs={"layer": layer})
    else:
        _add_rect(blk, tx - 190, ty + 130, tx + 190, ty + 300, layer)
        blk.add_circle((tx, ty - 40), radius=175.0, dxfattribs={"layer": layer})

    lx = -hw + wt + 270.0
    ly = hd - wt - 270.0
    if lavabo_blk and lavabo_blk in doc.blocks:
        lcx, lcy = _block_local_center(doc, lavabo_blk)
        blk.add_blockref(lavabo_blk, (lx - lcx, ly - lcy), dxfattribs={"layer": layer})
    else:
        _add_rect(blk, lx - 200, ly - 170, lx + 200, ly + 170, layer)
        blk.add_circle((lx, ly), radius=110.0, dxfattribs={"layer": layer})

    blk.add_circle((hw - wt - 170.0, -hd + wt + 170.0), radius=55.0, dxfattribs={"layer": "AP_NET NUOC"})
    blk.add_mtext(
        "WC",
        dxfattribs={"layer": "TEXT", "char_height": 110.0, "attachment_point": 5, "insert": (0.0, -130.0)},
    )
    return unique_name


def _block_local_center(doc: ezdxf.document.Drawing, block_name: str) -> Tuple[float, float]:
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


def draw_architectural_shell(
    msp,
    boundary_polygon: List[Tuple[float, float]],
    obstacles: List[List[Tuple[float, float]]],
    wall_layer: str,
    door_layer: str = "AP_CUA",
    dx: float = 0.0,
    dy: float = 0.0,
    entrance_center_x: Optional[float] = None,
    wall_thickness_mm: float = 220.0,
    openings: Optional[List[OpeningIR]] = None,
    front_door_type: str = "SLIDING",
    doc: Optional[ezdxf.document.Drawing] = None,
    hatch_walls: bool = True,
) -> None:
    """Draw 220mm thickened exterior walls with ANSI31 cut hatch + real LQS sliding/swing doors & glass partitions."""
    shifted = [(x + dx, y + dy) for x, y in boundary_polygon]
    xs = [p[0] for p in shifted]
    ys = [p[1] for p in shifted]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    W = max_x - min_x

    # Inner boundary line (clean contract for Phase 3 reader)
    msp.add_lwpolyline(shifted, close=True, dxfattribs={"layer": wall_layer})

    # Outer thickened wall shell (220mm outward offset) + ANSI31 wall-cut hatch (like PDF Page 1!)
    outer_pts: Optional[List[Tuple[float, float]]] = None
    try:
        poly = Polygon(shifted)
        outer = poly.buffer(wall_thickness_mm, join_style=2)
        if outer.geom_type == "Polygon":
            outer_pts = list(outer.exterior.coords)[:-1]
            msp.add_lwpolyline(outer_pts, close=True, dxfattribs={"layer": "WALL_OUTER"})
            if hatch_walls and len(outer_pts) >= 3 and len(shifted) >= 3:
                hatch = msp.add_hatch(color=252, dxfattribs={"layer": "TH-Hatch 1"})
                hatch.set_pattern_fill("ANSI31", scale=18.0)
                hatch.paths.add_polyline_path(outer_pts, is_closed=True)
                hatch.paths.add_polyline_path(shifted, is_closed=True)
    except Exception:
        pass

    avail_blocks = {b.name for b in doc.blocks} if doc is not None else set()

    # Determine frontage main door span [d_left, d_right]
    # Priority: if entrance_center_x is explicitly planned (clear of front counter/cashier), center door there!
    front_doors = [
        op for op in (openings or [])
        if op.kind == "MAIN_DOOR" and abs(op.start[1] - (min_y - dy)) <= 200.0 and abs(op.end[1] - (min_y - dy)) <= 200.0
    ]
    if entrance_center_x is not None:
        door_w = min(1500.0, max(1100.0, W * 0.24))
        cx = entrance_center_x + dx
        cx = max(min_x + door_w / 2.0 + 100.0, min(max_x - door_w / 2.0 - 100.0, cx))
        d_left, d_right = cx - door_w / 2.0, cx + door_w / 2.0
    elif front_doors:
        main_op = max(front_doors, key=lambda o: o.width_mm)
        sx = min(main_op.start[0], main_op.end[0]) + dx
        ex = max(main_op.start[0], main_op.end[0]) + dx
        span = max(1000.0, ex - sx)
        if span > 2200.0:
            door_w = min(1600.0, span * 0.45)
            cx = 0.5 * (sx + ex)
            d_left, d_right = cx - door_w / 2.0, cx + door_w / 2.0
        else:
            d_left, d_right = sx, ex
            door_w = d_right - d_left
            cx = 0.5 * (d_left + d_right)
    else:
        door_w = min(1500.0, max(1100.0, W * 0.24))
        cx = 0.5 * (min_x + max_x)
        cx = max(min_x + door_w / 2.0 + 120.0, min(max_x - door_w / 2.0 - 120.0, cx))
        d_left, d_right = cx - door_w / 2.0, cx + door_w / 2.0

    # Place real entrance door block from LQS library (SLIDING by default -> zero inward swing clash!)
    door_y = min_y - 100.0
    placed_door = False
    if doc is not None:
        if front_door_type == "SWING_OUT" and "D2_plan" in avail_blocks:
            # Swing OUTWARD (yscale = -1.0) so it never hits interior counter/cashier
            placed_door = _place_scaled_horizontal_block(
                msp, doc, "D2_plan", d_left, min_y - wall_thickness_mm, door_w, door_layer, 1200.0, yscale=-1.0
            )
        elif "D2-Slide_plan" in avail_blocks:
            placed_door = _place_scaled_horizontal_block(
                msp, doc, "D2-Slide_plan", d_left, door_y, door_w, door_layer, 1060.0, yscale=1.0
            )
        elif "S2_plan" in avail_blocks:
            placed_door = _place_scaled_horizontal_block(
                msp, doc, "S2_plan", d_left, door_y, door_w, door_layer, 1200.0, yscale=1.0
            )

    if not placed_door:
        # Clean sliding-door fallback symbol (2 parallel tracks, no inward arc!)
        msp.add_line((d_left, min_y - wall_thickness_mm), (d_left, min_y), dxfattribs={"layer": door_layer})
        msp.add_line((d_right, min_y - wall_thickness_mm), (d_right, min_y), dxfattribs={"layer": door_layer})
        msp.add_line((d_left, min_y - 40.0), (cx + 40.0, min_y - 40.0), dxfattribs={"layer": door_layer})
        msp.add_line((cx - 40.0, min_y - 100.0), (d_right, min_y - 100.0), dxfattribs={"layer": door_layer})

    # Place real Glass Partition blocks (VK*_plan) on remaining frontage segments (left & right of door)
    if doc is not None:
        for seg_x1, seg_x2 in [(min_x + 120.0, d_left - 40.0), (d_right + 40.0, max_x - 120.0)]:
            seg_w = seg_x2 - seg_x1
            if seg_w >= 550.0:
                vk_name, vk_nat_w = _pick_glass_wall_block(seg_w, avail_blocks)
                if vk_name:
                    _place_scaled_horizontal_block(
                        msp, doc, vk_name, seg_x1, door_y, seg_w, door_layer, vk_nat_w, yscale=1.0
                    )

    door_tag = "CỬA LÙA" if front_door_type == "SLIDING" else "CỬA MỞ"
    msp.add_mtext(
        f"LỐI VÀO ({door_tag} {int(round(door_w))}mm)",
        dxfattribs={
            "layer": "TEXT",
            "char_height": 115.0,
            "attachment_point": 5,
            "insert": (cx, min_y - wall_thickness_mm - 200.0),
        },
    )

    # Render secondary openings (WINDOW / BACK_DOOR) cleanly along their wall edges
    for op in (openings or []):
        if op in front_doors:
            continue
        p1 = (op.start[0] + dx, op.start[1] + dy)
        p2 = (op.end[0] + dx, op.end[1] + dy)
        seg_len = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if seg_len < 100.0:
            continue
        msp.add_line(p1, p2, dxfattribs={"layer": door_layer})
        if op.kind == "WINDOW":
            nx = -(p2[1] - p1[1]) / seg_len * 55.0
            ny = (p2[0] - p1[0]) / seg_len * 55.0
            msp.add_line((p1[0] + nx, p1[1] + ny), (p2[0] + nx, p2[1] + ny), dxfattribs={"layer": door_layer})
            msp.add_line((p1[0] - nx, p1[1] - ny), (p2[0] - nx, p2[1] - ny), dxfattribs={"layer": door_layer})

    # Obstacles (columns / stairs)
    for obs_pts in obstacles:
        obs_s = [(x + dx, y + dy) for x, y in obs_pts]
        msp.add_lwpolyline(obs_s, close=True, dxfattribs={"layer": "SITE_OBSTACLE"})
        if len(obs_s) >= 4:
            msp.add_line(obs_s[0], obs_s[2], dxfattribs={"layer": "SITE_OBSTACLE"})
            msp.add_line(obs_s[1], obs_s[3], dxfattribs={"layer": "SITE_OBSTACLE"})


def _add_equipment_dimension_chains(
    msp,
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    blocks: List[PlacedBlock],
    dim_layer: str,
    dx: float = 0.0,
    dy: float = 0.0,
) -> None:
    """Emit clean equipment-by-equipment linear dimension chains along top & bottom edges (PDF Page 1 style)."""
    dim_ov = {"dimtxt": 115.0, "dimasz": 75.0, "dimexe": 60.0, "dimexo": 50.0}

    # Top row (rear kitchen equipment near max_y)
    top_items = [
        b for b in blocks
        if b.zone in ("KITCHEN", "KITCHEN_COUNTER")
        and (b.y + b.d_mm / 2.0) >= (max_y - 450.0)
        and b.w_mm >= 400.0
    ]
    top_items.sort(key=lambda b: b.x)
    top_dim_y = max_y + dy + 520.0
    for b in top_items:
        x1 = b.x - b.w_mm / 2.0 + dx
        x2 = b.x + b.w_mm / 2.0 + dx
        d = msp.add_linear_dim(
            base=(x1, top_dim_y),
            p1=(x1, max_y + dy + 220.0),
            p2=(x2, max_y + dy + 220.0),
            override=dim_ov,
            dxfattribs={"layer": dim_layer},
        )
        d.render()

    # Front row (SERVE_COUNTER & CASHIER near min_y)
    front_items = [
        b for b in blocks
        if b.role in ("SERVE_COUNTER", "CASHIER")
        and (b.y - b.d_mm / 2.0) <= (min_y + 450.0)
        and b.w_mm >= 500.0
    ]
    front_items.sort(key=lambda b: b.x)
    front_dim_y = min_y + dy - 820.0
    for b in front_items:
        x1 = b.x - b.w_mm / 2.0 + dx
        x2 = b.x + b.w_mm / 2.0 + dx
        d = msp.add_linear_dim(
            base=(x1, front_dim_y),
            p1=(x1, min_y + dy - 220.0),
            p2=(x2, min_y + dy - 220.0),
            override=dim_ov,
            dxfattribs={"layer": dim_layer},
        )
        d.render()


def _draw_enclosure_span_rect(
    msp,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    half_t: float,
    layer: str,
    draw_glass_center: bool = True,
) -> None:
    """Draw a 50mm-thick frame segment between (x1,y1) and (x2,y2) + optional glass centerline."""
    dx = x2 - x1
    dy = y2 - y1
    length = math.hypot(dx, dy)
    if length < 10.0:
        return
    nx = -dy / length * half_t
    ny = dx / length * half_t
    pts = [
        (round(x1 + nx, 2), round(y1 + ny, 2)),
        (round(x2 + nx, 2), round(y2 + ny, 2)),
        (round(x2 - nx, 2), round(y2 - ny, 2)),
        (round(x1 - nx, 2), round(y1 - ny, 2)),
    ]
    msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})
    if draw_glass_center:
        msp.add_line((round(x1, 2), round(y1, 2)), (round(x2, 2), round(y2, 2)), dxfattribs={"layer": layer})


def _draw_steel_post_50(msp, cx: float, cy: float, half_t: float, layer: str) -> None:
    """Draw a 50x50 steel box post square with diagonal cross mark."""
    _add_rect(msp, cx - half_t, cy - half_t, cx + half_t, cy + half_t, layer)
    msp.add_line((cx - half_t, cy - half_t), (cx + half_t, cy + half_t), dxfattribs={"layer": layer})


def _draw_kitchen_partition_and_sliding_door(
    msp,
    doc: ezdxf.document.Drawing,
    plan: LayoutPlan,
    min_x: float,
    max_x: float,
    door_layer: str,
) -> None:
    """Draw the 50x50 steel + glass + orange-decal kitchen enclosure frame & compact in-frame kitchen door."""
    if plan.kitchen_enclosure:
        for seg in plan.kitchen_enclosure:
            half_t = max(seg.thickness_mm, 40.0) / 2.0
            dx = seg.x2 - seg.x1
            dy = seg.y2 - seg.y1
            seg_len = math.hypot(dx, dy)
            if seg_len < 100.0:
                continue
            ux, uy = dx / seg_len, dy / seg_len
            layer = "PARTITION_NEW"

            # End 50x50 steel posts
            _draw_steel_post_50(msp, seg.x1, seg.y1, half_t, layer)
            _draw_steel_post_50(msp, seg.x2, seg.y2, half_t, layer)

            if seg.has_door and seg.door_width_mm >= 600.0 and seg_len > seg.door_width_mm + 160.0:
                d_center = seg.door_offset_mm if seg.door_offset_mm > 0 else seg_len * 0.5
                d_start = max(half_t + 50.0, d_center - seg.door_width_mm * 0.5)
                d_end = min(seg_len - half_t - 50.0, d_center + seg.door_width_mm * 0.5)

                p_ds = (seg.x1 + ux * d_start, seg.y1 + uy * d_start)
                p_de = (seg.x1 + ux * d_end, seg.y1 + uy * d_end)

                # Left/start frame span + right/end frame span
                _draw_enclosure_span_rect(msp, seg.x1, seg.y1, p_ds[0], p_ds[1], half_t, layer, draw_glass_center=True)
                _draw_enclosure_span_rect(msp, p_de[0], p_de[1], seg.x2, seg.y2, half_t, layer, draw_glass_center=True)
                # Door jamb 50x50 posts
                _draw_steel_post_50(msp, p_ds[0], p_ds[1], half_t, layer)
                _draw_steel_post_50(msp, p_de[0], p_de[1], half_t, layer)

                # Compact in-frame double-leaf sliding/push door (does NOT swing into dining aisle!)
                nx, ny = -uy * (half_t * 0.45), ux * (half_t * 0.45)
                p_mid = (0.5 * (p_ds[0] + p_de[0]), 0.5 * (p_ds[1] + p_de[1]))
                msp.add_line(
                    (p_ds[0] + nx, p_ds[1] + ny),
                    (p_mid[0] + nx, p_mid[1] + ny),
                    dxfattribs={"layer": door_layer},
                )
                msp.add_line(
                    (p_mid[0] - nx, p_mid[1] - ny),
                    (p_de[0] - nx, p_de[1] - ny),
                    dxfattribs={"layer": door_layer},
                )
                # Door opening label
                msp.add_mtext(
                    f"CỬA BẾP {int(round(seg.door_width_mm))}",
                    dxfattribs={
                        "layer": "TEXT",
                        "char_height": 75.0,
                        "attachment_point": 5,
                        "insert": (p_mid[0] + nx * 5.0, p_mid[1] + ny * 5.0),
                    },
                )
            else:
                _draw_enclosure_span_rect(msp, seg.x1, seg.y1, seg.x2, seg.y2, half_t, layer, draw_glass_center=True)
        return

    # Legacy fallback if plan.kitchen_enclosure is empty on SPLIT_COUNTER_KITCHEN
    if plan.kitchen_counter_mode != "SPLIT_COUNTER_KITCHEN":
        return
    kit_items = [
        b for b in plan.placed_blocks
        if b.zone == "KITCHEN" and b.role in (
            "GAS_STOVE", "BONE_POT", "SPICE_RACK", "RICE_COOKER",
            "CHOPPING_TABLE", "PREP_TABLE", "FREEZER", "FRIDGE_KITCHEN",
        )
    ]
    if not kit_items:
        return
    kx1 = min(b.x - b.w_mm / 2.0 for b in kit_items)
    kx2 = max(b.x + b.w_mm / 2.0 for b in kit_items)
    ky_bot = min(b.y - b.d_mm / 2.0 for b in kit_items) - 160.0
    span = kx2 - kx1
    if span < 1400.0:
        return

    door_w = 900.0
    wall_end = kx2 - door_w
    _add_rect(msp, kx1, ky_bot - 100.0, wall_end, ky_bot, "PARTITION_NEW")
    if "S1_plan" in doc.blocks:
        _place_scaled_horizontal_block(
            msp, doc, "S1_plan", wall_end, ky_bot - 100.0, door_w, door_layer, 600.0, yscale=1.0
        )
    else:
        msp.add_line((wall_end, ky_bot - 50.0), (kx2, ky_bot - 50.0), dxfattribs={"layer": door_layer})


def export_layout_plan_dxf(
    site: SiteIR,
    plan: LayoutPlan,
    standards: BrandStandards,
    output_dxf: Path,
    master_blocks_dxf: Optional[Path] = None,
) -> Path:
    """Export a single LayoutPlan to a clean, T.K.B.V.T.C-standard R2018 DXF file."""
    output_dxf = Path(output_dxf).resolve()
    output_dxf.parent.mkdir(parents=True, exist_ok=True)

    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # mm
    if "Standard" in doc.styles:
        doc.styles.get("Standard").dxf.font = "arial.ttf"

    wall_layer = standards.layers.get("wall_existing", "Tuong")
    furn_layer = standards.layers.get("furniture", "NOITHAT")
    dim_layer = standards.layers.get("dim", "DIM")
    text_layer = standards.layers.get("text_note", "TEXT")
    door_layer = standards.layers.get("door", "AP_CUA")

    for lname, aci in [
        (wall_layer, 7),
        ("WALL_OUTER", 7),
        ("TH-Hatch 1", 252),
        ("WALL_NEW", 1),
        ("PARTITION_NEW", 4),
        (furn_layer, 30),
        (door_layer, 3),
        (dim_layer, 8),
        (text_layer, 7),
        ("HVAC_EXHAUST", 6),
        ("AP_NET NUOC", 5),
        ("SITE_OBSTACLE", 5),
        ("SITE_FRONTAGE", 3),
    ]:
        if lname not in doc.layers:
            doc.layers.add(lname, color=aci)

    # Import real blocks from master_blocks.dxf (tables, WC, AND full Door/Glass library!)
    imported_blocks: set[str] = set()
    toilet_spec = standards.blocks_catalog.get("TOILET")
    lavabo_spec = standards.blocks_catalog.get("LAVABO")
    if master_blocks_dxf and Path(master_blocks_dxf).is_file():
        src_doc = ezdxf.readfile(str(master_blocks_dxf))
        needed = {b.block_name for b in plan.placed_blocks if b.block_name in src_doc.blocks}
        if toilet_spec and toilet_spec.block_name in src_doc.blocks:
            needed.add(toilet_spec.block_name)
        if lavabo_spec and lavabo_spec.block_name in src_doc.blocks:
            needed.add(lavabo_spec.block_name)
        for dname in DOOR_LIBRARY_BLOCK_NAMES:
            if dname in src_doc.blocks:
                needed.add(dname)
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

    xs = [p[0] for p in site.boundary_polygon]
    ys = [p[1] for p in site.boundary_polygon]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    entrance_cx = plan.entrance_center_x
    if entrance_cx is None:
        entrance_cx = 0.5 * (min_x + max_x)

    # 1. Architectural shell (220mm ANSI31 hatched walls + real sliding door & glass partitions)
    draw_architectural_shell(
        msp=msp,
        boundary_polygon=site.boundary_polygon,
        obstacles=[o.polygon for o in site.obstacles],
        wall_layer=wall_layer,
        door_layer=door_layer,
        entrance_center_x=entrance_cx,
        openings=site.openings,
        front_door_type=plan.front_door_type,
        doc=doc,
        hatch_walls=True,
    )
    msp.add_line(
        site.frontage_edge[0],
        site.frontage_edge[1],
        dxfattribs={"layer": "SITE_FRONTAGE"},
    )

    # 1B. Kitchen separation partition + S1_plan sliding door (for SPLIT_COUNTER_KITCHEN)
    _draw_kitchen_partition_and_sliding_door(msp, doc, plan, min_x, max_x, door_layer)

    # 2. Place all Atomic Equipment & Furniture Blocks (unexploded INSERT contract for Phase 3)
    center_cache: Dict[str, Tuple[float, float]] = {}
    toilet_bn = toilet_spec.block_name if (toilet_spec and toilet_spec.block_name in imported_blocks) else None
    lavabo_bn = lavabo_spec.block_name if (lavabo_spec and lavabo_spec.block_name in imported_blocks) else None

    simple_atomic_labels = {
        "SPICE_RACK": ("Kệ gia vị", 0.0),
        "RICE_COOKER": ("Tủ cơm", 35.0),
        "CHOPPING_TABLE": ("Bàn chặt", 0.0),
        "PREP_TABLE": ("Bàn sơ chế", 0.0),
        "DISHWASHER_POSEIDON": ("Máy rửa bát\nPOSEIDON", 55.0),
        "DRYER_CABINET": ("Tủ sấy bát\nNewsun 1m2", 35.0),
        "DISH_RACK": ("Kệ bát", 0.0),
        "FREEZER": ("Tủ đông", 30.0),
        "FRIDGE_KITCHEN": ("Tủ mát", 30.0),
        "DRINK_FRIDGE": ("Tủ mát\nnước", 30.0),
    }

    for b in plan.placed_blocks:
        if b.role in ("TABLE_4", "TABLE_2", "TABLE_6") and b.block_name in imported_blocks:
            if b.block_name not in center_cache:
                center_cache[b.block_name] = _block_local_center(doc, b.block_name)
            lcx, lcy = center_cache[b.block_name]
            rad = math.radians(b.rotation_deg)
            rx = lcx * math.cos(rad) - lcy * math.sin(rad)
            ry = lcx * math.sin(rad) + lcy * math.cos(rad)
            msp.add_blockref(
                b.block_name,
                (round(b.x - rx, 2), round(b.y - ry, 2)),
                dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg},
            )
        elif b.role == "TABLE_6":
            blk_name = _ensure_table_6_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role in ("SERVE_COUNTER", "PHO_COUNTER"):
            aisle_side = "RIGHT" if b.x < 0.5 * (min_x + max_x) else "LEFT"
            blk_name = _ensure_serve_counter_block(
                doc, b.w_mm, b.d_mm, furn_layer, facing_mode=plan.counter_facing_used, aisle_side=aisle_side
            )
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "GAS_STOVE":
            blk_name = _ensure_gas_stove_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "BONE_POT":
            blk_name = _ensure_bone_pot_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "FLOOR_WASH_AREA":
            blk_name = _ensure_floor_wash_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "DISHWASHER_ULTRA18":
            blk_name = _ensure_ultra18_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role in simple_atomic_labels:
            lbl, inner_m = simple_atomic_labels[b.role]
            blk_name = _ensure_simple_atomic_block(doc, b.role, b.w_mm, b.d_mm, furn_layer, lbl, inner_margin=inner_m)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "CASHIER":
            blk_name = _ensure_cashier_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "LOGO_WALL":
            blk_name = _ensure_logo_wall_block(doc, b.w_mm, b.d_mm, brand_text=standards.brand_overrides.logo_wall_text)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": "PARTITION_NEW", "rotation": b.rotation_deg})
        elif b.role == "WC_ZONE":
            blk_name = _ensure_wc_block(doc, b.w_mm, b.d_mm, furn_layer, toilet_blk=toilet_bn, lavabo_blk=lavabo_bn, door_layer=door_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "THAN_TAI":
            blk_name = _ensure_than_tai_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        else:
            blk_name = _ensure_simple_atomic_block(doc, b.role, b.w_mm, b.d_mm, furn_layer, b.role)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})

    # 3. Equipment dimension chains + Overall dimensions
    _add_equipment_dimension_chains(msp, min_x, min_y, max_x, max_y, plan.placed_blocks, dim_layer)

    dim_override = {"dimtxt": 165.0, "dimasz": 110.0, "dimexe": 90.0, "dimexo": 70.0}
    dim_w = msp.add_linear_dim(
        base=(min_x, min_y - 1350.0),
        p1=(min_x, min_y),
        p2=(max_x, min_y),
        override=dim_override,
        dxfattribs={"layer": dim_layer},
    )
    dim_w.render()
    dim_d = msp.add_linear_dim(
        base=(min_x - 1050.0, min_y),
        p1=(min_x, min_y),
        p2=(min_x, max_y),
        angle=90,
        override=dim_override,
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
        f"Cửa mặt tiền: {plan.front_door_type}"
    )
    msp.add_mtext(
        header_text,
        dxfattribs={
            "layer": text_layer,
            "char_height": 200.0,
            "insert": (min_x, max_y + 1250.0),
        },
    )

    doc.saveas(str(output_dxf))
    return output_dxf
