"""Parametric Detail Sheet Generators (KT-04, KT-07, KT-08, KT-09, KT-10) for T.K.B.V.T.C v2.0.

Replicates the exact 5 technical fabrication detail sheets from the reference 9-page PDF:
- KT-04: CHI TIẾT MÁNG THOÁT NƯỚC (MB vị trí ống thoát, MB vỉ lót sàn 250, Mặt cắt ốp gạch 20-210-20 x S200)
- KT-07: MẶT CHÍNH QUẦY RA ĐỒ (Parametric width from approved plan, H=3500, thép hộp 50x50, Logo, Menu, Kính, Ra đồ)
- KT-08: BÀN RA ĐỒ (Parametric width x 900 x H800, mặt đá 40, sắt hộp 40x40 + 20x20, khoét đá 2 nồi phở)
- KT-09: BÀN CHẶT XƯƠNG, BÀN SƠ CHẾ (Parametric width x 600 x H800, mặt đá 40, sắt hộp 40x40)
- KT-10: KỆ BÁT (Parametric width x 600 x H1700, 4 tầng, hộp 30 & nan 20 bước 100)
"""

from __future__ import annotations

import math
from typing import Tuple


def _rect(msp, x1: float, y1: float, x2: float, y2: float, layer: str) -> None:
    msp.add_lwpolyline(
        [(x1, y1), (x2, y1), (x2, y2), (x1, y2)],
        close=True,
        dxfattribs={"layer": layer},
    )


def _leader_note(
    msp,
    p_target: Tuple[float, float],
    p_elbow: Tuple[float, float],
    p_end: Tuple[float, float],
    text: str,
    char_h: float,
    text_layer: str = "TEXT",
    dim_layer: str = "DIM",
    align_right: bool = False,
) -> None:
    """Draw a clean architectural callout leader (target -> elbow -> horizontal shelf + text)."""
    msp.add_lwpolyline([p_target, p_elbow, p_end], dxfattribs={"layer": dim_layer})
    # Small arrowhead circle/dot at target
    msp.add_circle(p_target, radius=max(12.0, char_h * 0.16), dxfattribs={"layer": dim_layer})
    att = 6 if align_right else 4  # middle-right vs middle-left
    tx = p_end[0] - char_h * 0.4 if align_right else p_end[0] + char_h * 0.4
    msp.add_mtext(
        text.replace("\n", "\\P"),
        dxfattribs={
            "layer": text_layer,
            "char_height": char_h,
            "attachment_point": att,
            "insert": (tx, p_end[1] + char_h * 0.25),
        },
    )


def _dim_h(
    msp,
    x1: float,
    x2: float,
    y_ref: float,
    y_line: float,
    dim_layer: str,
    dim_txt: float,
    override_text: str | None = None,
) -> None:
    ov = {"dimtxt": dim_txt, "dimasz": dim_txt * 0.65, "dimexe": dim_txt * 0.5, "dimexo": dim_txt * 0.4}
    kwargs = {"override": ov, "dxfattribs": {"layer": dim_layer}}
    if override_text is not None:
        kwargs["text"] = override_text
    d = msp.add_linear_dim(base=(x1, y_line), p1=(x1, y_ref), p2=(x2, y_ref), **kwargs)
    d.render()


def _dim_v(
    msp,
    y1: float,
    y2: float,
    x_ref: float,
    x_line: float,
    dim_layer: str,
    dim_txt: float,
    override_text: str | None = None,
) -> None:
    ov = {"dimtxt": dim_txt, "dimasz": dim_txt * 0.65, "dimexe": dim_txt * 0.5, "dimexo": dim_txt * 0.4}
    kwargs = {"override": ov, "dxfattribs": {"layer": dim_layer}, "angle": 90}
    if override_text is not None:
        kwargs["text"] = override_text
    d = msp.add_linear_dim(base=(x_line, y1), p1=(x_ref, y1), p2=(x_ref, y2), **kwargs)
    d.render()


def _sheet_subtitle(msp, cx: float, y: float, title: str, char_h: float, text_layer: str = "TEXT") -> None:
    msp.add_mtext(
        title,
        dxfattribs={
            "layer": text_layer,
            "char_height": char_h,
            "attachment_point": 5,
            "insert": (cx, y),
        },
    )


# =============================================================================
# KT-04: CHI TIẾT MÁNG THOÁT NƯỚC (PDF Page 3)
# =============================================================================


def draw_detail_drain_trench(
    msp,
    zone_x0: float,
    zone_y0: float,
    zone_w: float,
    zone_h: float,
    layer_main: str = "NOITHAT",
    dim_layer: str = "DIM",
    text_layer: str = "TEXT",
) -> None:
    """Draw KT-04: 3 orthographic views of the 250x200 floor drainage trench (PDF Page 3)."""
    cx = zone_x0 + zone_w * 0.5
    s = min(zone_w / 1400.0, zone_h / 1200.0)
    k = max(1.0, s * 0.70)
    ch_sub = 28.0 * k
    ch_title = 46.0 * k
    dim_txt = 22.0 * k

    # 1. Top view: MẶT BẰNG THỂ HIỆN VỊ TRÍ ỐNG THOÁT
    w1, h1 = 680.0 * k, 70.0 * k
    y1 = zone_y0 + zone_h * 0.84
    _rect(msp, cx - w1 / 2, y1, cx + w1 / 2, y1 + h1, layer_main)
    step1 = 18.0 * k
    x = cx - w1 / 2 + step1
    while x < cx + w1 / 2 - 4:
        msp.add_line((x, y1), (x, y1 + h1), dxfattribs={"layer": dim_layer})
        x += step1
    _sheet_subtitle(msp, cx, y1 - 42.0 * k, "MẶT BẰNG THỂ HIỆN VỊ TRÍ ỐNG THOÁT", ch_sub, text_layer)

    # 2. Middle view: MẶT BẰNG VỈ LÓT SÀN (250mm wide)
    w2, h2 = 860.0 * k, 230.0 * k
    y2 = zone_y0 + zone_h * 0.56
    _rect(msp, cx - w2 / 2, y2, cx + w2 / 2, y2 + h2, layer_main)
    pad2 = 15.0 * k
    _rect(msp, cx - w2 / 2 + pad2, y2 + pad2, cx + w2 / 2 - pad2, y2 + h2 - pad2, layer_main)
    step2 = 22.0 * k
    x = cx - w2 / 2 + pad2 + step2
    while x < cx + w2 / 2 - pad2 - 4:
        msp.add_line((x, y2 + pad2), (x, y2 + h2 - pad2), dxfattribs={"layer": dim_layer})
        x += step2
    _dim_v(msp, y2, y2 + h2, cx - w2 / 2, cx - w2 / 2 - 75.0 * k, dim_layer, dim_txt, override_text="250")
    _sheet_subtitle(msp, cx, y2 - 42.0 * k, "MẶT BẰNG VỈ LÓT SÀN", ch_sub, text_layer)

    # 3. Bottom view: MẶT CẮT HOÀN THIỆN SAU KHI ỐP GẠCH (20 + 210 + 20 = 250, depth 200)
    sc_x = cx
    sc_top = zone_y0 + zone_h * 0.40
    t_wall = 20.0 * k
    inner_w = 210.0 * k
    total_w = 250.0 * k
    depth = 200.0 * k
    slab_ext = 100.0 * k
    slab_bot = sc_top - depth - 95.0 * k

    # U-shaped masonry/concrete section outline
    u_pts = [
        (sc_x - total_w / 2 - slab_ext, sc_top),
        (sc_x - total_w / 2, sc_top),
        (sc_x - total_w / 2, sc_top - depth),
        (sc_x + total_w / 2, sc_top - depth),
        (sc_x + total_w / 2, sc_top),
        (sc_x + total_w / 2 + slab_ext, sc_top),
        (sc_x + total_w / 2 + slab_ext, slab_bot),
        (sc_x - total_w / 2 - slab_ext, slab_bot),
    ]
    msp.add_lwpolyline(u_pts, close=True, dxfattribs={"layer": layer_main})
    # Ceramic tile lining (20mm thick on sides & bottom)
    _rect(msp, sc_x - total_w / 2, sc_top - depth, sc_x - inner_w / 2, sc_top, layer_main)
    _rect(msp, sc_x + inner_w / 2, sc_top - depth, sc_x + total_w / 2, sc_top, layer_main)
    _rect(msp, sc_x - inner_w / 2, sc_top - depth, sc_x + inner_w / 2, sc_top - depth + t_wall, layer_main)
    # Grate bar at top
    _rect(msp, sc_x - inner_w / 2, sc_top - 15.0 * k, sc_x + inner_w / 2, sc_top, dim_layer)

    # Subtle grid hatch on concrete surround
    try:
        h = msp.add_hatch(color=252, dxfattribs={"layer": "TH-Hatch 1"})
        h.set_pattern_fill("NET", scale=max(2.0, 4.0 * k))
        h.paths.add_polyline_path(u_pts, is_closed=True)
    except Exception:
        pass

    # Dimensions (20 | 210 | 20, total 250, depth 200)
    _dim_h(msp, sc_x - total_w / 2, sc_x - inner_w / 2, sc_top, sc_top + 40.0 * k, dim_layer, dim_txt * 0.85, "20")
    _dim_h(msp, sc_x - inner_w / 2, sc_x + inner_w / 2, sc_top, sc_top + 40.0 * k, dim_layer, dim_txt * 0.85, "210")
    _dim_h(msp, sc_x + inner_w / 2, sc_x + total_w / 2, sc_top, sc_top + 40.0 * k, dim_layer, dim_txt * 0.85, "20")
    _dim_h(msp, sc_x - total_w / 2, sc_x + total_w / 2, sc_top, sc_top + 95.0 * k, dim_layer, dim_txt, "250")
    _dim_v(msp, sc_top - depth, sc_top, sc_x, sc_x + 15.0 * k, dim_layer, dim_txt * 0.9, "200")

    # Leaders
    _leader_note(
        msp,
        (sc_x - inner_w / 2 - t_wall * 0.5, sc_top - 30.0 * k),
        (sc_x - total_w / 2 - 60.0 * k, sc_top + 55.0 * k),
        (sc_x - total_w / 2 - 220.0 * k, sc_top + 55.0 * k),
        "Ốp gạch men",
        ch_sub * 0.85,
        text_layer,
        dim_layer,
        align_right=True,
    )
    _leader_note(
        msp,
        (sc_x - 30.0 * k, sc_top - depth + t_wall * 0.5),
        (sc_x - total_w / 2 - 120.0 * k, slab_bot - 30.0 * k),
        (sc_x - total_w / 2 - 300.0 * k, slab_bot - 30.0 * k),
        "Lót nền bằng gạch men",
        ch_sub * 0.85,
        text_layer,
        dim_layer,
        align_right=True,
    )
    _sheet_subtitle(msp, cx, slab_bot - 55.0 * k, "MẶT CẮT HOÀN THIỆN SAU KHI ỐP GẠCH", ch_sub, text_layer)
    _sheet_subtitle(msp, cx, zone_y0 + zone_h * 0.08, "CHI TIẾT MÁNG THOÁT NƯỚC", ch_title, text_layer)


# =============================================================================
# KT-07: MẶT CHÍNH QUẦY RA ĐỒ — Parametric (PDF Page 6)
# =============================================================================


def draw_detail_counter_front(
    msp,
    zone_x0: float,
    zone_y0: float,
    zone_w: float,
    zone_h: float,
    counter_len_mm: float = 3600.0,
    total_h_mm: float = 3500.0,
    layer_main: str = "NOITHAT",
    dim_layer: str = "DIM",
    text_layer: str = "TEXT",
) -> None:
    """Draw KT-07: Parametric Front Elevation of Serving Counter (PDF Page 6)."""
    W = max(2000.0, round(counter_len_mm, 0))
    H = total_h_mm
    k = min((zone_w * 0.46) / W, (zone_h * 0.62) / H)

    x0 = zone_x0 + (zone_w - W * k) * 0.5
    y0 = zone_y0 + zone_h * 0.17
    x1 = x0 + W * k
    y1 = y0 + H * k

    post = 50.0 * k
    base_h = 800.0 * k
    stone_t = 40.0 * k
    logo_h = 850.0 * k
    menu_h = 620.0 * k
    serve_open_h = 340.0 * k

    # Outer 50x50 steel frame
    _rect(msp, x0, y0, x1, y1, layer_main)
    _rect(msp, x0 + post, y0 + base_h, x1 - post, y1 - post, layer_main)

    # Top Logo Signboard band (H=850)
    y_logo_bot = y1 - post - logo_h
    _rect(msp, x0 + post, y_logo_bot - post, x1 - post, y_logo_bot, layer_main)

    # Menu photo band below Logo
    y_menu_bot = y_logo_bot - post - menu_h
    msp.add_line((x0 + post, y_menu_bot), (x1 - post, y_menu_bot), dxfattribs={"layer": layer_main})

    # Base counter (H=800, stone top 40mm, vertical alu panel joints)
    _rect(msp, x0, y0 + base_h - stone_t, x1, y0 + base_h, layer_main)
    inner_w = (W - 80.0) * k
    wing_w = inner_w * 0.25
    mid_w = inner_w * 0.50
    _rect(msp, x0 + 40.0 * k, y0, x1 - 40.0 * k, y0 + base_h - stone_t, layer_main)
    msp.add_line((x0 + 40.0 * k + wing_w, y0), (x0 + 40.0 * k + wing_w, y0 + base_h - stone_t), dxfattribs={"layer": layer_main})
    msp.add_line((x0 + 40.0 * k + wing_w + mid_w, y0), (x0 + 40.0 * k + wing_w + mid_w, y0 + base_h - stone_t), dxfattribs={"layer": layer_main})

    # Serving window opening (center 50% width, height 340mm above stone counter)
    sx1 = x0 + 40.0 * k + wing_w
    sx2 = sx1 + mid_w
    sy_top = y0 + base_h + serve_open_h
    _rect(msp, sx1, y0 + base_h, sx2, sy_top, layer_main)

    # Glass hatch in glass area above base & around serving opening
    try:
        glass_poly = [
            (x0 + post, y0 + base_h),
            (sx1, y0 + base_h),
            (sx1, sy_top),
            (sx2, sy_top),
            (sx2, y0 + base_h),
            (x1 - post, y0 + base_h),
            (x1 - post, y_menu_bot),
            (x0 + post, y_menu_bot),
        ]
        h = msp.add_hatch(color=252, dxfattribs={"layer": "TH-Hatch 1"})
        h.set_pattern_fill("ANSI31", scale=max(8.0, 22.0 * k))
        h.paths.add_polyline_path(glass_poly, is_closed=True)
    except Exception:
        pass

    dim_txt = max(85.0, 105.0 * k)
    ch_lbl = max(95.0, 115.0 * k)
    ch_title = max(130.0, 160.0 * k)

    # Top horizontal dimensions
    _dim_h(msp, x0, x0 + post, y1, y1 + 180.0 * k, dim_layer, dim_txt * 0.85, "50")
    _dim_h(msp, x0 + post, x1 - post, y1, y1 + 180.0 * k, dim_layer, dim_txt, f"{int(W - 100)}")
    _dim_h(msp, x1 - post, x1, y1, y1 + 180.0 * k, dim_layer, dim_txt * 0.85, "50")
    _dim_h(msp, x0, x1, y1, y1 + 420.0 * k, dim_layer, dim_txt, f"{int(W)}")

    # Bottom horizontal dimensions
    _dim_h(msp, x0 + 40.0 * k, sx1, y0, y0 - 200.0 * k, dim_layer, dim_txt * 0.9, f"{int(round((W - 80) * 0.25))}")
    _dim_h(msp, sx1, sx2, y0, y0 - 200.0 * k, dim_layer, dim_txt * 0.9, f"{int(round((W - 80) * 0.50))}")
    _dim_h(msp, sx2, x1 - 40.0 * k, y0, y0 - 200.0 * k, dim_layer, dim_txt * 0.9, f"{int(round((W - 80) * 0.25))}")

    # Right vertical dimensions
    _dim_v(msp, y0, y0 + base_h, x1, x1 + 220.0 * k, dim_layer, dim_txt, "800")
    _dim_v(msp, y0 + base_h, y_logo_bot - post, x1, x1 + 220.0 * k, dim_layer, dim_txt, f"{int(H - 800 - 950)}")
    _dim_v(msp, y_logo_bot - post, y1, x1, x1 + 220.0 * k, dim_layer, dim_txt, "950")
    _dim_v(msp, y0, y1, x1, x1 + 480.0 * k, dim_layer, dim_txt, f"{int(H)}")

    # Left & right Leaders matching PDF Page 6
    _leader_note(msp, (x0 + 400 * k, y_logo_bot + logo_h * 0.5), (x0 - 160 * k, y_logo_bot + logo_h * 0.5), (x0 - 460 * k, y_logo_bot + logo_h * 0.5), "LOGO BIỂN HIỆU", ch_lbl, text_layer, dim_layer, align_right=True)
    _leader_note(msp, (x0 + 400 * k, y_menu_bot + menu_h * 0.5), (x0 - 160 * k, y_menu_bot + menu_h * 0.5), (x0 - 460 * k, y_menu_bot + menu_h * 0.5), "Menu tranh ảnh", ch_lbl, text_layer, dim_layer, align_right=True)
    _leader_note(msp, (x1 - post * 0.5, y_logo_bot - post * 0.5), (x1 + 560 * k, y_logo_bot - post * 0.5), (x1 + 800 * k, y_logo_bot - post * 0.5), "Thép hộp 50x50", ch_lbl, text_layer, dim_layer, align_right=False)
    _leader_note(msp, (x1 - 240 * k, y0 + base_h + 600 * k), (x1 + 560 * k, y0 + base_h + 600 * k), (x1 + 800 * k, y0 + base_h + 600 * k), "Kính", ch_lbl, text_layer, dim_layer, align_right=False)
    _leader_note(msp, (0.5 * (sx1 + sx2), y0 + base_h + serve_open_h * 0.5), (x1 + 560 * k, y0 + base_h + serve_open_h * 0.5), (x1 + 800 * k, y0 + base_h + serve_open_h * 0.5), "Ra đồ", ch_lbl, text_layer, dim_layer, align_right=False)

    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, zone_y0 + zone_h * 0.06, f"MẶT CHÍNH QUẦY RA ĐỒ (L={int(W)}mm)", ch_title, text_layer)


# =============================================================================
# KT-08: BÀN RA ĐỒ — Parametric (PDF Page 7)
# =============================================================================


def draw_detail_serve_table(
    msp,
    zone_x0: float,
    zone_y0: float,
    zone_w: float,
    zone_h: float,
    counter_len_mm: float = 3600.0,
    counter_d_mm: float = 900.0,
    layer_main: str = "NOITHAT",
    dim_layer: str = "DIM",
    text_layer: str = "TEXT",
) -> None:
    """Draw KT-08: Parametric Elevation + Plan of Serving Table with 2 Pho Pot Cutouts (PDF Page 7)."""
    W = max(2000.0, round(counter_len_mm, 0))
    D = max(750.0, round(counter_d_mm, 0))
    H = 800.0
    k = min((zone_w * 0.48) / W, (zone_h * 0.23) / max(H, D))

    x0 = zone_x0 + zone_w * 0.14
    x1 = x0 + W * k
    dim_txt = max(80.0, 88.0 * k)
    ch_lbl = max(82.0, 92.0 * k)
    ch_title = max(120.0, 145.0 * k)

    # Compute parametric pot positions (2 cutouts symmetric around center)
    pot1_d = 460.0
    pot2_d = 520.0
    mid_gap = min(700.0, W * 0.20)
    left_span = max(350.0, (W - pot1_d - pot2_d - mid_gap) * 0.52)
    p1_cx = x0 + (left_span + pot1_d * 0.5) * k
    p2_cx = x0 + (left_span + pot1_d + mid_gap + pot2_d * 0.5) * k

    # --- TOP: MẶT ĐỨNG BÀN RA ĐỒ ---
    ey0 = zone_y0 + zone_h * 0.58
    ey1 = ey0 + H * k
    stone_t = 40.0 * k
    tube = 40.0 * k
    shelf_y = ey0 + 200.0 * k

    # Stone top (40mm) + steel frame (40x40) + lower shelf (200mm)
    _rect(msp, x0, ey1 - stone_t, x1, ey1, layer_main)
    _rect(msp, x0, ey0, x0 + tube, ey1 - stone_t, layer_main)
    _rect(msp, x1 - tube, ey0, x1, ey1 - stone_t, layer_main)
    _rect(msp, x0 + tube, ey1 - stone_t - tube, x1 - tube, ey1 - stone_t, layer_main)
    _rect(msp, x0 + tube, shelf_y, x1 - tube, shelf_y + 20.0 * k, layer_main)

    # Intermediate support legs framing the 2 pot bays
    for leg_x in (p1_cx - pot1_d * 0.55 * k, p1_cx + pot1_d * 0.55 * k, p2_cx - pot2_d * 0.55 * k, p2_cx + pot2_d * 0.55 * k):
        _rect(msp, leg_x - tube * 0.5, ey0, leg_x + tube * 0.5, ey1 - stone_t - tube, layer_main)

    _dim_h(msp, x0, x1, ey1, ey1 + 260.0 * k, dim_layer, dim_txt, f"{int(W)}")
    _dim_v(msp, ey0, shelf_y, x1, x1 + 200.0 * k, dim_layer, dim_txt * 0.9, "200")
    _dim_v(msp, shelf_y, ey1 - stone_t, x1, x1 + 200.0 * k, dim_layer, dim_txt * 0.9, "560")
    _dim_v(msp, ey0, ey1, x1, x1 + 420.0 * k, dim_layer, dim_txt, "800")

    _leader_note(msp, (x1 - 300 * k, ey1 - stone_t * 0.5), (x1 + 120 * k, ey1 + 220 * k), (x1 + 380 * k, ey1 + 220 * k), "Mặt đá", ch_lbl, text_layer, dim_layer)
    _leader_note(msp, (x1 - tube * 0.5, ey0 + 420 * k), (x1 + 460 * k, ey0 + 420 * k), (x1 + 680 * k, ey0 + 420 * k), "Sắt hộp 40x40", ch_lbl, text_layer, dim_layer)
    _leader_note(msp, (x1 - 200 * k, shelf_y + 10 * k), (x1 + 120 * k, ey0 - 150 * k), (x1 + 360 * k, ey0 - 150 * k), "Sắt hộp 20x20\ngắn tấm alu mặt", ch_lbl * 0.9, text_layer, dim_layer)
    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, ey0 - 200.0 * k, "MẶT ĐỨNG BÀN RA ĐỒ", ch_lbl * 1.15, text_layer)

    # --- BOTTOM: MẶT BẰNG BÀN RA ĐỒ (2 Pho Pot Cutouts) ---
    py0 = zone_y0 + zone_h * 0.21
    py1 = py0 + D * k
    _rect(msp, x0, py0, x1, py1, layer_main)
    msp.add_circle((p1_cx, py0 + pot1_d * 0.55 * k), radius=pot1_d * 0.5 * k, dxfattribs={"layer": layer_main})
    msp.add_circle((p2_cx, py0 + pot2_d * 0.55 * k), radius=pot2_d * 0.5 * k, dxfattribs={"layer": layer_main})

    _dim_v(msp, py0, py1, x1, x1 + 220.0 * k, dim_layer, dim_txt, f"{int(D)}")
    _dim_h(msp, x0, x1, py0, py0 - 240.0 * k, dim_layer, dim_txt, f"{int(W)}")

    _leader_note(
        msp,
        (p1_cx, py0 + pot1_d * 0.55 * k),
        (p1_cx - 120 * k, py1 + 190 * k),
        (x0 + 20 * k, py1 + 190 * k),
        "Khoét đá vừa 2 nồi phở theo kích thước thực tế",
        ch_lbl,
        text_layer,
        dim_layer,
        align_right=False,
    )
    msp.add_line((p2_cx, py0 + pot2_d * 0.55 * k), (p1_cx - 120 * k, py1 + 190 * k), dxfattribs={"layer": dim_layer})
    _leader_note(msp, (x1 - 150 * k, py0 + D * 0.45 * k), (x1 + 260 * k, py0 - 120 * k), (x1 + 520 * k, py0 - 120 * k), "Mặt đá", ch_lbl, text_layer, dim_layer)

    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, py0 - 380.0 * k, "MẶT BẰNG BÀN RA ĐỒ", ch_lbl * 1.15, text_layer)
    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, zone_y0 + zone_h * 0.05, f"BÀN RA ĐỒ (L={int(W)}x{int(D)}xH800)", ch_title, text_layer)


# =============================================================================
# KT-09: BÀN CHẶT XƯƠNG, BÀN SƠ CHẾ — Parametric (PDF Page 8)
# =============================================================================


def draw_detail_chopping_prep_table(
    msp,
    zone_x0: float,
    zone_y0: float,
    zone_w: float,
    zone_h: float,
    table_w_mm: float = 1200.0,
    table_d_mm: float = 600.0,
    layer_main: str = "NOITHAT",
    dim_layer: str = "DIM",
    text_layer: str = "TEXT",
) -> None:
    """Draw KT-09: Elevation + Plan of Chopping / Prep Table (PDF Page 8)."""
    W = max(1000.0, round(table_w_mm, 0))
    D = max(550.0, round(table_d_mm, 0))
    H = 800.0
    k = min((zone_w * 0.42) / W, (zone_h * 0.28) / H)

    x0 = zone_x0 + (zone_w - W * k) * 0.5
    x1 = x0 + W * k
    dim_txt = max(75.0, 55.0 * k)
    ch_lbl = max(85.0, 62.0 * k)
    ch_title = max(120.0, 90.0 * k)

    # Top: Elevation
    ey0 = zone_y0 + zone_h * 0.58
    ey1 = ey0 + H * k
    stone_t = 40.0 * k
    tube = 40.0 * k
    shelf_y = ey0 + 200.0 * k

    _rect(msp, x0, ey1 - stone_t, x1, ey1, layer_main)
    _rect(msp, x0, ey0, x0 + tube, ey1 - stone_t, layer_main)
    _rect(msp, x1 - tube, ey0, x1, ey1 - stone_t, layer_main)
    _rect(msp, x0 + tube, ey1 - stone_t - tube, x1 - tube, ey1 - stone_t, layer_main)
    _rect(msp, x0 + tube, shelf_y, x1 - tube, shelf_y + 20.0 * k, layer_main)

    _dim_h(msp, x0 + tube, x1 - tube, ey1, ey1 + 110.0 * k, dim_layer, dim_txt * 0.9, f"{int(W - 80)}")
    _dim_h(msp, x0, x1, ey1, ey1 + 220.0 * k, dim_layer, dim_txt, f"{int(W)}")
    _dim_v(msp, ey0, shelf_y, x0, x0 - 110.0 * k, dim_layer, dim_txt * 0.85, "200")
    _dim_v(msp, shelf_y, ey1 - stone_t, x0, x0 - 110.0 * k, dim_layer, dim_txt * 0.85, "560")
    _dim_v(msp, ey0, ey1, x0, x0 - 240.0 * k, dim_layer, dim_txt, "800")

    _leader_note(msp, (x1 - 120 * k, ey1 - stone_t * 0.5), (x1 + 80 * k, ey1 + 160 * k), (x1 + 260 * k, ey1 + 160 * k), "Mặt đá dày 40", ch_lbl, text_layer, dim_layer)
    _leader_note(msp, (x1 - tube * 0.5, ey0 + 400 * k), (x1 + 140 * k, ey0 + 400 * k), (x1 + 320 * k, ey0 + 400 * k), "Sắt hộp 40x40", ch_lbl, text_layer, dim_layer)
    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, ey0 - 140.0 * k, "MẶT ĐỨNG BÀN CHẶT XƯƠNG", ch_lbl * 1.1, text_layer)

    # Bottom: Plan
    py0 = zone_y0 + zone_h * 0.22
    py1 = py0 + D * k
    _rect(msp, x0, py0, x1, py1, layer_main)
    _dim_h(msp, x0, x1, py1, py1 + 120.0 * k, dim_layer, dim_txt, f"{int(W)}")
    _dim_v(msp, py0, py1, x0, x0 - 140.0 * k, dim_layer, dim_txt, f"{int(D)}")
    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, py0 - 140.0 * k, "MẶT BẰNG BÀN CHẶT XƯƠNG", ch_lbl * 1.1, text_layer)
    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, zone_y0 + zone_h * 0.06, f"BÀN CHẶT XƯƠNG, BÀN SƠ CHẾ ({int(W)}x{int(D)}xH800)", ch_title, text_layer)


# =============================================================================
# KT-10: KỆ BÁT — Parametric (PDF Page 9)
# =============================================================================


def draw_detail_dish_rack(
    msp,
    zone_x0: float,
    zone_y0: float,
    zone_w: float,
    zone_h: float,
    rack_w_mm: float = 1500.0,
    rack_d_mm: float = 600.0,
    rack_h_mm: float = 1700.0,
    layer_main: str = "NOITHAT",
    dim_layer: str = "DIM",
    text_layer: str = "TEXT",
) -> None:
    """Draw KT-10: Elevation + Plan of 4-Tier Dish Rack (PDF Page 9)."""
    W = max(1000.0, round(rack_w_mm, 0))
    D = max(500.0, round(rack_d_mm, 0))
    H = rack_h_mm
    k = min((zone_w * 0.44) / W, (zone_h * 0.40) / H)

    x0 = zone_x0 + (zone_w - W * k) * 0.5
    x1 = x0 + W * k
    dim_txt = max(75.0, 65.0 * k)
    ch_lbl = max(85.0, 75.0 * k)
    ch_title = max(120.0, 105.0 * k)

    # Top: 4-tier Elevation (1700mm tall)
    ey0 = zone_y0 + zone_h * 0.47
    ey1 = ey0 + H * k
    tube = 30.0 * k
    # Legs
    _rect(msp, x0, ey0, x0 + tube, ey1, layer_main)
    _rect(msp, x1 - tube, ey0, x1, ey1, layer_main)
    # 4 horizontal tiers (200, 700, 1200, 1670)
    tier_heights = [200.0, 700.0, 1200.0, H - 30.0]
    for th in tier_heights:
        _rect(msp, x0 + tube, ey0 + th * k, x1 - tube, ey0 + (th + 30.0) * k, layer_main)

    _dim_h(msp, x0 + tube, x1 - tube, ey1, ey1 + 120.0 * k, dim_layer, dim_txt * 0.9, f"{int(W - 60)}")
    _dim_h(msp, x0, x1, ey1, ey1 + 260.0 * k, dim_layer, dim_txt, f"{int(W)}")
    _dim_v(msp, ey0, ey0 + 200 * k, x0, x0 - 120 * k, dim_layer, dim_txt * 0.85, "200")
    _dim_v(msp, ey0 + 230 * k, ey0 + 700 * k, x0, x0 - 120 * k, dim_layer, dim_txt * 0.85, "470")
    _dim_v(msp, ey0 + 730 * k, ey0 + 1200 * k, x0, x0 - 120 * k, dim_layer, dim_txt * 0.85, "470")
    _dim_v(msp, ey0 + 1230 * k, ey0 + (H - 30) * k, x0, x0 - 120 * k, dim_layer, dim_txt * 0.85, "440")
    _dim_v(msp, ey0, ey1, x0, x0 - 280 * k, dim_layer, dim_txt, f"{int(H)}")
    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, ey0 - 140.0 * k, "MẶT ĐỨNG", ch_lbl * 1.1, text_layer)

    # Bottom: Slatted Plan (600mm deep, slats 20mm @ 100mm pitch)
    py0 = zone_y0 + zone_h * 0.17
    py1 = py0 + D * k
    _rect(msp, x0, py0, x1, py1, layer_main)
    # Center vertical brace (20mm)
    mid_x = 0.5 * (x0 + x1)
    _rect(msp, mid_x - 10.0 * k, py0 + tube, mid_x + 10.0 * k, py1 - tube, layer_main)
    # Horizontal stainless steel slats
    y_slat = py0 + 100.0 * k
    while y_slat < py1 - 60.0 * k:
        _rect(msp, x0 + tube, y_slat, x1 - tube, y_slat + 20.0 * k, dim_layer)
        y_slat += 100.0 * k

    _dim_h(msp, x0, x1, py1, py1 + 120.0 * k, dim_layer, dim_txt, f"{int(W)}")
    _dim_v(msp, py0, py1, x0, x0 - 160.0 * k, dim_layer, dim_txt, f"{int(D)}")
    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, py0 - 140.0 * k, "MẶT BẰNG", ch_lbl * 1.1, text_layer)
    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, zone_y0 + zone_h * 0.05, f"KỆ BÁT ({int(W)}x{int(D)}xH{int(H)})", ch_title, text_layer)
