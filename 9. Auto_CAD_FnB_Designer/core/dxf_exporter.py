"""Export Phase 2 LayoutPlans to detailed architectural AutoCAD R2018 DXF."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import ezdxf
from ezdxf import bbox as ezdxf_bbox
from ezdxf.addons import Importer
from shapely.geometry import Polygon

from core.schemas import BrandStandards, LayoutPlan, PlacedBlock, SiteIR


def _add_rect(blk, x1: float, y1: float, x2: float, y2: float, layer: str) -> None:
    blk.add_lwpolyline(
        [(x1, y1), (x2, y1), (x2, y2), (x1, y2)],
        close=True,
        dxfattribs={"layer": layer},
    )


def _add_burner_or_pot(blk, cx: float, cy: float, r: float, layer: str, label: str = "") -> None:
    blk.add_circle((cx, cy), radius=r, dxfattribs={"layer": layer})
    blk.add_circle((cx, cy), radius=r * 0.78, dxfattribs={"layer": layer})
    blk.add_line((cx - r * 0.55, cy), (cx + r * 0.55, cy), dxfattribs={"layer": layer})
    blk.add_line((cx, cy - r * 0.55), (cx, cy + r * 0.55), dxfattribs={"layer": layer})
    if label:
        blk.add_mtext(
            label,
            dxfattribs={
                "layer": "TEXT",
                "char_height": max(65.0, min(110.0, r * 0.42)),
                "attachment_point": 5,
                "insert": (cx, cy),
            },
        )


def _add_sink_double(blk, x1: float, y1: float, x2: float, y2: float, layer: str) -> None:
    _add_rect(blk, x1, y1, x2, y2, layer)
    w = x2 - x1
    h = y2 - y1
    pad_x = max(45.0, w * 0.06)
    pad_y = max(45.0, h * 0.12)
    mid_x = 0.5 * (x1 + x2)
    # Left & right bowls
    _add_rect(blk, x1 + pad_x, y1 + pad_y, mid_x - pad_x * 0.5, y2 - pad_y, layer)
    _add_rect(blk, mid_x + pad_x * 0.5, y1 + pad_y, x2 - pad_x, y2 - pad_y, layer)
    # Drain circles
    r_drain = min(35.0, min(w, h) * 0.06)
    blk.add_circle((0.5 * (x1 + mid_x), 0.5 * (y1 + y2)), radius=r_drain, dxfattribs={"layer": layer})
    blk.add_circle((0.5 * (mid_x + x2), 0.5 * (y1 + y2)), radius=r_drain, dxfattribs={"layer": layer})


def _add_sink_single(blk, x1: float, y1: float, x2: float, y2: float, layer: str, label: str = "CHẬU SƠ CHẾ") -> None:
    _add_rect(blk, x1, y1, x2, y2, layer)
    w = x2 - x1
    h = y2 - y1
    pad_x = max(40.0, w * 0.12)
    pad_y = max(45.0, h * 0.14)
    _add_rect(blk, x1 + pad_x, y1 + pad_y, x2 - pad_x, y2 - pad_y, layer)
    r_drain = min(35.0, min(w, h) * 0.08)
    cx = 0.5 * (x1 + x2)
    cy = 0.5 * (y1 + y2)
    blk.add_circle((cx, cy), radius=r_drain, dxfattribs={"layer": layer})
    if label:
        blk.add_mtext(
            label,
            dxfattribs={
                "layer": "TEXT",
                "char_height": max(60.0, min(95.0, min(w, h) * 0.16)),
                "attachment_point": 5,
                "insert": (cx, cy),
            },
        )


def _add_appliance_box(blk, x1: float, y1: float, x2: float, y2: float, layer: str, label: str) -> None:
    _add_rect(blk, x1, y1, x2, y2, layer)
    # Subtle inner diagonal corner mark for refrigeration/prep
    blk.add_line((x1, y1), (x2, y2), dxfattribs={"layer": layer})
    blk.add_mtext(
        label,
        dxfattribs={
            "layer": "TEXT",
            "char_height": max(65.0, min(115.0, min(x2 - x1, y2 - y1) * 0.18)),
            "attachment_point": 5,
            "insert": (0.5 * (x1 + x2), 0.5 * (y1 + y2)),
        },
    )


def _add_door_swing(
    msp,
    hinge_x: float,
    hinge_y: float,
    width: float,
    start_angle: float,
    end_angle: float,
    leaf_angle: float,
    layer: str = "A-Cua",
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


def _ensure_than_tai_block(doc: ezdxf.document.Drawing, w_mm: float, d_mm: float, layer: str) -> str:
    """Bàn Thần Tài chuẩn project_20/21: ô vuông góc cửa + vòng tròn bát hương."""
    unique_name = f"THAN_TAI_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)
    blk.add_circle((0.0, 0.0), radius=min(hw, hd) * 0.56, dxfattribs={"layer": layer})
    blk.add_mtext(
        "THẦN TÀI",
        dxfattribs={"layer": "TEXT", "char_height": 70.0, "attachment_point": 5, "insert": (0.0, -hd - 95.0)},
    )
    return unique_name


def _ensure_drink_fridge_block(doc: ezdxf.document.Drawing, w_mm: float, d_mm: float, layer: str) -> str:
    """Tủ Mát Bán Nước tách riêng ngoài khu khách (chuẩn project_18/21)."""
    unique_name = f"DRINK_FRIDGE_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_appliance_box(blk, -hw, -hd, hw, hd, layer, "TỦ MÁT NƯỚC")
    return unique_name


def _ensure_dishwash_block(
    doc: ezdxf.document.Drawing,
    w_mm: float,
    d_mm: float,
    layer: str,
    dishwash_type: str = "SINK_WASH",
) -> str:
    """Khu Rửa Bát tách ẩm góc cuối nhà (Rửa bệt/chậu 2 hố hoặc Máy rửa bát 1m8)."""
    tag = "M18" if dishwash_type == "DISHWASHER_1M8" else "SINK"
    unique_name = f"DISHWASH_ZONE_{tag}_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)
    # Keep drainage trench strictly INSIDE block footprint so it never collides with adjacent tables
    trench_h = min(150.0, d_mm * 0.20)
    equip_y1 = -hd + trench_h + 25.0
    _add_rect(blk, -hw + 35, -hd + 15, hw - 35, -hd + trench_h, "AP_NET NUOC")
    if dishwash_type == "DISHWASHER_1M8":
        _add_appliance_box(blk, -hw + 35, equip_y1, hw * 0.35, hd - 35, layer, "MÁY RỬA BÁT 1M8")
        _add_sink_double(blk, hw * 0.38, equip_y1, hw - 35, hd - 35, layer)
    else:
        _add_sink_double(blk, -hw + 35, equip_y1, hw * 0.30, hd - 35, layer)
        _add_appliance_box(blk, hw * 0.34, equip_y1, hw - 35, hd - 35, layer, "PHƠI ĐỒ")
    blk.add_mtext(
        "KHU RỬA BÁT",
        dxfattribs={"layer": "TEXT", "char_height": 95.0, "attachment_point": 5, "insert": (0.0, 0.5 * (equip_y1 + hd - 35))},
    )
    return unique_name


def _ensure_pho_counter_block(
    doc: ezdxf.document.Drawing,
    w_mm: float,
    d_mm: float,
    layer: str,
) -> str:
    """Quầy Ra Đồ 2 lớp chuẩn project_21: lớp ngoài Bàn Ra Đồ mặt đá, lớp trong Nồi Chan + Nồi Chần + Kệ bát."""
    unique_name = f"PHO_COUNTER_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name

    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)

    if w_mm >= d_mm:
        # 2-layer counter: top strip (+Y facing dining) = Bàn Ra Đồ; bottom strip = Nồi Chan + Nồi Chần + Kệ bát
        split_y = hd - min(380.0, d_mm * 0.36)
        _add_rect(blk, -hw + 30, split_y, hw - 30, hd - 30, layer)
        blk.add_mtext(
            "BÀN RA ĐỒ MẶT ĐÁ",
            dxfattribs={"layer": "TEXT", "char_height": 95.0, "attachment_point": 5, "insert": (0.0, 0.5 * (split_y + hd - 30))},
        )
        # Inner strip: Nồi Chan + Nồi Chần + Kệ Bát
        pot_cy = 0.5 * (-hd + 30 + split_y)
        pot_r1 = min(200.0, (split_y - (-hd + 30)) * 0.38)
        pot_r2 = min(175.0, (split_y - (-hd + 30)) * 0.34)
        _add_burner_or_pot(blk, -hw + w_mm * 0.18, pot_cy, pot_r1, layer, "CHAN")
        _add_burner_or_pot(blk, -hw + w_mm * 0.42, pot_cy, pot_r2, layer, "CHẦN")
        _add_appliance_box(blk, -hw + w_mm * 0.62, -hd + 35, hw - 35, split_y - 25, layer, "KỆ BÁT GIA VỊ")
    else:
        pot_r1 = min(200.0, w_mm * 0.27)
        pot_r2 = min(175.0, w_mm * 0.23)
        _add_burner_or_pot(blk, 0.0, -hd + d_mm * 0.18, pot_r1, layer, "CHAN")
        _add_burner_or_pot(blk, 0.0, -hd + d_mm * 0.40, pot_r2, layer, "CHẦN")
        _add_appliance_box(blk, -hw + 50, -hd + d_mm * 0.58, hw - 50, hd - 50, layer, "RA ĐỒ & KỆ BÁT")
    return unique_name


def _ensure_cashier_block(
    doc: ezdxf.document.Drawing,
    w_mm: float,
    d_mm: float,
    layer: str,
) -> str:
    unique_name = f"CASHIER_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)
    # POS monitor box + staff chair circle
    _add_rect(blk, -160.0, 40.0, 160.0, hd - 90.0, layer)
    blk.add_circle((0.0, -hd * 0.45), radius=min(160.0, min(w_mm, d_mm) * 0.2), dxfattribs={"layer": layer})
    blk.add_mtext(
        "THU NGÂN",
        dxfattribs={
            "layer": "TEXT",
            "char_height": min(110.0, max(70.0, min(w_mm, d_mm) * 0.13)),
            "attachment_point": 5,
            "insert": (0.0, 0.0),
        },
    )
    return unique_name


def _ensure_back_kitchen_block(
    doc: ezdxf.document.Drawing,
    w_mm: float,
    d_mm: float,
    layer: str,
    has_separate_dishwash: bool = False,
) -> str:
    """Bếp Nấu chuẩn 23 mẫu thật: [Bếp ga CN 2 họng + Nồi Xương sát nhau dưới 1 Chụp Hút Mùi chung] + Rãnh thoát sàn 250 + Sơ chế/Rửa bát + Bàn chặt + Tủ đông + Tủ mát."""
    prefix = "BACK_KITCHEN_SEP" if has_separate_dishwash else "BACK_KITCHEN"
    unique_name = f"{prefix}_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    wall_t = 110.0

    # Partition wall along bottom edge (facing dining) with 900mm entry opening on right
    entry_w = min(900.0, w_mm * 0.28)
    _add_rect(blk, -hw, -hd, hw - entry_w, -hd + wall_t, "PARTITION_NEW")
    _add_rect(blk, -hw, -hd, hw, hd, layer)

    # Top hot-cooking & wet strip (against rear wall, depth ~700mm)
    strip_d = min(700.0, d_mm * 0.34)
    y_top = hd - 35.0
    y_bot = y_top - strip_d

    # 1A. Industrial 2-burner gas stove (left 30%)
    x0 = -hw + 35.0
    stove_x2 = -hw + w_mm * 0.31
    _add_rect(blk, x0, y_bot, stove_x2, y_top, layer)
    b_step = (stove_x2 - x0) / 2.0
    for i in range(2):
        _add_burner_or_pot(blk, x0 + (i + 0.5) * b_step, 0.5 * (y_bot + y_top), min(145.0, strip_d * 0.26), layer, f"G{i+1}")

    # 1B. Bone-simmering pot (NỒI XƯƠNG) placed IMMEDIATELY ADJACENT to gas stove (next 20%)
    bone_x2 = stove_x2 + w_mm * 0.20
    _add_rect(blk, stove_x2 + 15.0, y_bot, bone_x2, y_top, layer)
    _add_burner_or_pot(
        blk,
        0.5 * (stove_x2 + 15.0 + bone_x2),
        0.5 * (y_bot + y_top),
        min(230.0, min(bone_x2 - stove_x2, strip_d) * 0.36),
        layer,
        "XƯƠNG",
    )

    # Shared Exhaust Hood outline covering BOTH Gas Stove + Bone Pot (H >= 2000mm)
    _add_rect(blk, x0 - 20.0, y_bot - 50.0, bone_x2 + 20.0, y_top + 20.0, "HVAC_EXHAUST")

    if has_separate_dishwash:
        # 2. Compact single prep sink (CHẬU SƠ CHẾ, next 16%) — avoids duplicating DISHWASH_ZONE
        sink_x2 = bone_x2 + w_mm * 0.16
        _add_sink_single(blk, bone_x2 + 25.0, y_bot, sink_x2, y_top, layer, "CHẬU SƠ CHẾ")
        # 3. Expanded Kệ Bát Gia Vị / Tủ Mát (remaining right ~31%)
        _add_appliance_box(blk, sink_x2 + 25.0, y_bot, hw - 35.0, y_top, layer, "KỆ BÁT GIA VỊ / TỦ MÁT")
        kitchen_label = "BẾP NẤU (GA + NỒI XƯƠNG + HÚT MÙI CHUNG) & SƠ CHẾ"
    else:
        # 2. Industrial double sink / Rửa bát (next 28%)
        sink_x2 = bone_x2 + w_mm * 0.28
        _add_sink_double(blk, bone_x2 + 30.0, y_bot, sink_x2, y_top, layer)
        # 3. Tủ Mát (right 19%)
        _add_appliance_box(blk, sink_x2 + 30.0, y_bot, hw - 35.0, y_top, layer, "TỦ MÁT")
        kitchen_label = "BẾP NẤU (GA + NỒI XƯƠNG + HÚT MÙI CHUNG) & RỬA BÁT"

    # Floor drainage trench 250mm wide running along cooking + bone pot + sink
    trench_y1 = y_bot - 260.0
    trench_y2 = y_bot - 40.0
    _add_rect(blk, x0, trench_y1, sink_x2, trench_y2, "AP_NET NUOC")

    # Bottom prep & freezer strip (along partition wall): Bàn chặt xương + Tủ đông
    prep_d = min(560.0, d_mm * 0.25)
    prep_y1 = -hd + wall_t + 30.0
    prep_y2 = prep_y1 + prep_d
    avail_bot_w = (hw - entry_w) - (-hw + 40.0) - 40.0
    if avail_bot_w >= 1300.0 and (trench_y1 - prep_y2) >= 500.0:
        mid_b = -hw + 40.0 + avail_bot_w * 0.54
        _add_appliance_box(blk, -hw + 40.0, prep_y1, mid_b - 20.0, prep_y2, layer, "BÀN CHẶT XƯƠNG")
        _add_appliance_box(blk, mid_b + 20.0, prep_y1, hw - entry_w - 40.0, prep_y2, layer, "TỦ ĐÔNG")

    blk.add_mtext(
        kitchen_label,
        dxfattribs={
            "layer": "TEXT",
            "char_height": min(115.0, max(75.0, w_mm * 0.028)),
            "attachment_point": 5,
            "insert": (0.0, 0.5 * (trench_y1 + prep_y2)),
        },
    )
    return unique_name


def _ensure_combined_kitchen_block(
    doc: ezdxf.document.Drawing,
    w_mm: float,
    d_mm: float,
    layer: str,
    facing_top: bool = True,
) -> str:
    """Khu Bếp & Quầy Gộp chuẩn 23 mẫu thật: Mặt khách là Quầy Ra Đồ (Chan+Chần+Kệ bát); Mặt tường là [Bếp ga 2 họng + Nồi Xương chung Hút Mùi] + Rửa bát + Tủ đông/mát."""
    tag = "F" if facing_top else "R"
    unique_name = f"COMBINED_KITCHEN_COUNTER_{tag}_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name

    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    _add_rect(blk, -hw, -hd, hw, hd, layer)

    serve_d = min(680.0, d_mm * 0.31)
    cook_d = min(660.0, d_mm * 0.31)

    if facing_top:
        s_y1, s_y2 = hd - serve_d, hd - 30.0
        c_y1, c_y2 = -hd + 30.0, -hd + cook_d
        trench_y1, trench_y2 = c_y2 + 30.0, c_y2 + 240.0
    else:
        s_y1, s_y2 = -hd + 30.0, -hd + serve_d
        c_y1, c_y2 = hd - cook_d, hd - 30.0
        trench_y1, trench_y2 = c_y1 - 240.0, c_y1 - 30.0

    # 1. Serving strip facing dining: Nồi Chan + Nồi Chần + Bàn Ra Đồ + Kệ Bát
    x0 = -hw + 35.0
    div1 = -hw + w_mm * 0.44
    div2 = hw - w_mm * 0.22
    _add_rect(blk, x0, s_y1, hw - 35.0, s_y2, layer)
    _add_burner_or_pot(blk, -hw + w_mm * 0.14, 0.5 * (s_y1 + s_y2), min(195.0, serve_d * 0.30), layer, "CHAN")
    _add_burner_or_pot(blk, -hw + w_mm * 0.32, 0.5 * (s_y1 + s_y2), min(175.0, serve_d * 0.27), layer, "CHẦN")
    blk.add_line((div1, s_y1), (div1, s_y2), dxfattribs={"layer": layer})
    blk.add_line((div2, s_y1), (div2, s_y2), dxfattribs={"layer": layer})
    blk.add_mtext(
        "BÀN RA ĐỒ",
        dxfattribs={"layer": "TEXT", "char_height": 95.0, "attachment_point": 5, "insert": (0.5 * (div1 + div2), 0.5 * (s_y1 + s_y2))},
    )
    _add_appliance_box(blk, div2 + 20.0, s_y1 + 25.0, hw - 50.0, s_y2 - 25.0, layer, "KỆ BÁT")

    # 2. Cooking & wet strip: [Bếp ga 2 họng + Nồi Xương under shared hood] + Rửa bát + Tủ Đông/Mát
    stove_x2 = -hw + w_mm * 0.28
    _add_rect(blk, x0, c_y1, stove_x2, c_y2, layer)
    for i in range(2):
        _add_burner_or_pot(blk, x0 + (i + 0.5) * ((stove_x2 - x0) / 2.0), 0.5 * (c_y1 + c_y2), min(135.0, cook_d * 0.26), layer, f"G{i+1}")

    bone_x2 = stove_x2 + w_mm * 0.20
    _add_rect(blk, stove_x2 + 15.0, c_y1, bone_x2, c_y2, layer)
    _add_burner_or_pot(blk, 0.5 * (stove_x2 + 15.0 + bone_x2), 0.5 * (c_y1 + c_y2), min(210.0, cook_d * 0.34), layer, "XƯƠNG")

    # Shared Exhaust Hood outline covering Gas Stove + Bone Pot
    _add_rect(blk, x0 - 15.0, c_y1 - 25.0, bone_x2 + 15.0, c_y2 + 25.0, "HVAC_EXHAUST")

    sink_x2 = bone_x2 + w_mm * 0.28
    _add_sink_double(blk, bone_x2 + 25.0, c_y1, sink_x2, c_y2, layer)
    _add_appliance_box(blk, sink_x2 + 25.0, c_y1, hw - 35.0, c_y2, layer, "TỦ ĐÔNG/MÁT")

    # Floor drain trench 250mm
    _add_rect(blk, x0, trench_y1, sink_x2, trench_y2, "AP_NET NUOC")

    blk.add_mtext(
        "KHU BẾP & QUẦY PHỞ GỘP (GA+XƯƠNG CHUNG HÚT MÙI)",
        dxfattribs={
            "layer": "TEXT",
            "char_height": min(110.0, max(72.0, w_mm * 0.026)),
            "attachment_point": 5,
            "insert": (0.0, 0.0),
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
) -> str:
    unique_name = f"WC_ZONE_{int(round(w_mm))}x{int(round(d_mm))}"
    if unique_name in doc.blocks:
        return unique_name
    blk = doc.blocks.new(name=unique_name)
    hw, hd = w_mm / 2.0, d_mm / 2.0
    wt = 110.0

    # Enclosure walls (110mm thick) with 700mm door opening on bottom-left
    door_w = min(700.0, w_mm * 0.5)
    # Left wall
    _add_rect(blk, -hw, -hd, -hw + wt, hd, "WALL_NEW")
    # Top wall
    _add_rect(blk, -hw, hd - wt, hw, hd, "WALL_NEW")
    # Right wall
    _add_rect(blk, hw - wt, -hd, hw, hd, "WALL_NEW")
    # Bottom wall segment (right of door)
    _add_rect(blk, -hw + wt + door_w, -hd, hw, -hd + wt, "WALL_NEW")

    # WC Door leaf + swing arc opening inward
    _add_door_swing(
        blk,
        hinge_x=-hw + wt,
        hinge_y=-hd + wt,
        width=door_w,
        start_angle=0.0,
        end_angle=90.0,
        leaf_angle=90.0,
        layer="A-Cua",
    )

    # Toilet (real block if imported, else architectural symbol)
    tx = hw - wt - 320.0
    ty = hd - wt - 420.0
    if toilet_blk and toilet_blk in doc.blocks:
        lcx, lcy = _block_local_center(doc, toilet_blk)
        blk.add_blockref(toilet_blk, (tx - lcx, ty - lcy), dxfattribs={"layer": layer})
    else:
        _add_rect(blk, tx - 210, ty + 140, tx + 210, ty + 320, layer)
        blk.add_circle((tx, ty - 40), radius=190.0, dxfattribs={"layer": layer})

    # Lavabo (real block if imported, else architectural symbol)
    lx = -hw + wt + 280.0
    ly = hd - wt - 280.0
    if lavabo_blk and lavabo_blk in doc.blocks:
        lcx, lcy = _block_local_center(doc, lavabo_blk)
        blk.add_blockref(lavabo_blk, (lx - lcx, ly - lcy), dxfattribs={"layer": layer})
    else:
        _add_rect(blk, lx - 220, ly - 180, lx + 220, ly + 180, layer)
        blk.add_circle((lx, ly), radius=120.0, dxfattribs={"layer": layer})

    # Floor drain
    blk.add_circle((hw - wt - 180.0, -hd + wt + 180.0), radius=65.0, dxfattribs={"layer": layer})
    blk.add_mtext(
        "WC",
        dxfattribs={
            "layer": "TEXT",
            "char_height": 130.0,
            "attachment_point": 5,
            "insert": (0.0, -100.0),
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


def draw_architectural_shell(
    msp,
    boundary_polygon: List[Tuple[float, float]],
    obstacles: List[List[Tuple[float, float]]],
    wall_layer: str,
    door_layer: str = "A-Cua",
    dx: float = 0.0,
    dy: float = 0.0,
    entrance_center_x: Optional[float] = None,
    wall_thickness_mm: float = 220.0,
) -> None:
    """Draw 220mm thickened exterior walls + frontage double-leaf entrance door with swing arcs."""
    shifted = [(x + dx, y + dy) for x, y in boundary_polygon]
    xs = [p[0] for p in shifted]
    ys = [p[1] for p in shifted]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    W = max_x - min_x

    # Inner boundary line (clean contract for Phase 3 reader)
    msp.add_lwpolyline(shifted, close=True, dxfattribs={"layer": wall_layer})

    # Outer thickened wall shell (220mm outward offset)
    try:
        poly = Polygon(shifted)
        outer = poly.buffer(wall_thickness_mm, join_style=2)
        if outer.geom_type == "Polygon":
            outer_pts = list(outer.exterior.coords)[:-1]
            msp.add_lwpolyline(outer_pts, close=True, dxfattribs={"layer": "WALL_OUTER"})
    except Exception:
        pass

    # Frontage double entrance door (width 1300..1600mm, cleared from front counter)
    door_w = min(1500.0, max(1100.0, W * 0.24))
    leaf_w = door_w / 2.0
    cx = (entrance_center_x + dx) if entrance_center_x is not None else (0.5 * (min_x + max_x))
    cx = max(min_x + leaf_w + 150.0, min(max_x - leaf_w - 150.0, cx))
    d_left = cx - leaf_w
    d_right = cx + leaf_w

    # Door jambs & threshold line
    msp.add_line((d_left, min_y - wall_thickness_mm), (d_left, min_y), dxfattribs={"layer": door_layer})
    msp.add_line((d_right, min_y - wall_thickness_mm), (d_right, min_y), dxfattribs={"layer": door_layer})
    msp.add_line((d_left, min_y), (d_right, min_y), dxfattribs={"layer": door_layer})

    # Double door leaves swinging inward (+Y)
    _add_door_swing(msp, d_left, min_y, leaf_w, 0.0, 90.0, 90.0, layer=door_layer)
    _add_door_swing(msp, d_right, min_y, leaf_w, 90.0, 180.0, 90.0, layer=door_layer)

    msp.add_mtext(
        "LỐI VÀO CHÍNH",
        dxfattribs={
            "layer": "TEXT",
            "char_height": 140.0,
            "attachment_point": 5,
            "insert": (cx, min_y - wall_thickness_mm - 260.0),
        },
    )

    # Obstacles (columns / stairs) with cross-X
    for obs_pts in obstacles:
        obs_s = [(x + dx, y + dy) for x, y in obs_pts]
        msp.add_lwpolyline(obs_s, close=True, dxfattribs={"layer": "SITE_OBSTACLE"})
        if len(obs_s) >= 4:
            msp.add_line(obs_s[0], obs_s[2], dxfattribs={"layer": "SITE_OBSTACLE"})
            msp.add_line(obs_s[1], obs_s[3], dxfattribs={"layer": "SITE_OBSTACLE"})


def export_layout_plan_dxf(
    site: SiteIR,
    plan: LayoutPlan,
    standards: BrandStandards,
    output_dxf: Path,
    master_blocks_dxf: Optional[Path] = None,
) -> Path:
    """Export a single LayoutPlan to a clean, detailed architectural R2018 DXF file."""
    output_dxf = Path(output_dxf).resolve()
    output_dxf.parent.mkdir(parents=True, exist_ok=True)

    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # mm

    wall_layer = standards.layers.get("wall_existing", "Tuong")
    furn_layer = standards.layers.get("furniture", "NOITHAT")
    dim_layer = standards.layers.get("dim", "DIM")
    text_layer = standards.layers.get("text_note", "TEXT")
    door_layer = standards.layers.get("door", "A-Cua")

    for lname, aci in [
        (wall_layer, 31),
        ("WALL_OUTER", 31),
        ("WALL_NEW", 1),
        ("PARTITION_NEW", 4),
        (furn_layer, 21),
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

    # Import real blocks from master_blocks.dxf (tables, toilet, lavabo)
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

    # Determine entrance center X away from any front counter/combined block
    xs = [p[0] for p in site.boundary_polygon]
    ys = [p[1] for p in site.boundary_polygon]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    W = max_x - min_x
    entrance_cx = 0.5 * (min_x + max_x)
    front_blocks = [
        b for b in plan.placed_blocks
        if b.role in ("PHO_COUNTER", "CASHIER", "COMBINED_KITCHEN_COUNTER")
        and (b.y - b.d_mm / 2.0) < (min_y + 1500.0)
    ]
    if front_blocks:
        fb_min_x = min(b.x - b.w_mm / 2.0 for b in front_blocks)
        fb_max_x = max(b.x + b.w_mm / 2.0 for b in front_blocks)
        left_gap = fb_min_x - min_x
        right_gap = max_x - fb_max_x
        if right_gap >= left_gap:
            entrance_cx = fb_max_x + right_gap / 2.0
        else:
            entrance_cx = min_x + left_gap / 2.0

    # 1. Draw architectural shell (220mm walls, double entrance door, obstacles)
    draw_architectural_shell(
        msp=msp,
        boundary_polygon=site.boundary_polygon,
        obstacles=[o.polygon for o in site.obstacles],
        wall_layer=wall_layer,
        door_layer=door_layer,
        entrance_center_x=entrance_cx,
    )
    msp.add_line(
        site.frontage_edge[0],
        site.frontage_edge[1],
        dxfattribs={"layer": "SITE_FRONTAGE"},
    )

    # 2. Place all blocks (preserving unexploded INSERT contract for Phase 3)
    center_cache: Dict[str, Tuple[float, float]] = {}
    toilet_bn = toilet_spec.block_name if (toilet_spec and toilet_spec.block_name in imported_blocks) else None
    lavabo_bn = lavabo_spec.block_name if (lavabo_spec and lavabo_spec.block_name in imported_blocks) else None
    has_separate_dishwash = any(blk.role == "DISHWASH_ZONE" for blk in plan.placed_blocks)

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
        elif b.role == "PHO_COUNTER":
            blk_name = _ensure_pho_counter_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "CASHIER":
            blk_name = _ensure_cashier_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "BACK_KITCHEN":
            blk_name = _ensure_back_kitchen_block(
                doc, b.w_mm, b.d_mm, furn_layer, has_separate_dishwash=has_separate_dishwash
            )
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "COMBINED_KITCHEN_COUNTER":
            facing_top = (plan.combined_zone_position != "REAR") and (b.y < 0.5 * (min_y + max_y))
            blk_name = _ensure_combined_kitchen_block(doc, b.w_mm, b.d_mm, furn_layer, facing_top=facing_top)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "WC_ZONE":
            blk_name = _ensure_wc_block(doc, b.w_mm, b.d_mm, furn_layer, toilet_blk=toilet_bn, lavabo_blk=lavabo_bn)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "THAN_TAI":
            blk_name = _ensure_than_tai_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "DRINK_FRIDGE":
            blk_name = _ensure_drink_fridge_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        elif b.role == "DISHWASH_ZONE":
            blk_name = _ensure_dishwash_block(doc, b.w_mm, b.d_mm, furn_layer, dishwash_type=plan.dishwash_type)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})
        else:
            blk_name = _ensure_pho_counter_block(doc, b.w_mm, b.d_mm, furn_layer)
            msp.add_blockref(blk_name, (round(b.x, 2), round(b.y, 2)), dxfattribs={"layer": furn_layer, "rotation": b.rotation_deg})

    # 3. Clean readable overall dimensions & plan title header
    dim_override = {"dimtxt": 180.0, "dimasz": 120.0, "dimexe": 100.0, "dimexo": 80.0}
    dim_w = msp.add_linear_dim(
        base=(min_x, min_y - 1050.0),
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
        f"Chế độ tầng: {plan.floor_mode}"
    )
    msp.add_mtext(
        header_text,
        dxfattribs={
            "layer": text_layer,
            "char_height": 220.0,
            "insert": (min_x, max_y + 1200.0),
        },
    )

    doc.saveas(str(output_dxf))
    return output_dxf
