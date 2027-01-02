"""Parametric Detail Sheet Generators (KT-04, KT-07, KT-08, KT-09, KT-10, KT-11, KT-12) for T.K.B.V.T.C v2.1.

Replicates all fabrication detail sheets from the reference 10-page PDF:
- KT-04: CHI TIẾT MÁNG THOÁT NƯỚC (MB vị trí ống thoát, MB vỉ lót sàn 250, Mặt cắt ốp gạch 20-210-20 x S200)
- KT-07: MẶT CHÍNH QUẦY BẾP (Parametric width from approved plan, H=3100 default / ceiling_height_mm, 3 tiers: Menu 900 + Kính 1400 w/ Ra đồ + Chân quầy 800)
- KT-08: MẶT BÊN QUẦY BẾP (Parametric side width x H=3100 / ceiling_height_mm, thép hộp 50x50, Decal cam 900 + Kính 1400 + Decal cam 800 + Cửa bếp 1200x2200)
- KT-09: BÀN RA ĐỒ (Parametric width x 900 x H800, mặt đá 40, sắt hộp 40x40 + 20x20, khoét đá 2 nồi phở)
- KT-10: BÀN CHẶT XƯƠNG, BÀN SƠ CHẾ (Parametric width x 600 x H800, mặt đá 40, sắt hộp 40x40)
- KT-11: KỆ BÁT (Parametric width x 600 x H1700, 4 tầng, hộp 30 & nan 20 bước 100)
- KT-12: BÀN THU NGÂN (1000x600xH1000, Mặt trong + Mặt cắt + Mặt bằng, ván 17, 2 hộc kéo, gờ che 233)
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
# KT-07: MẶT CHÍNH QUẦY BẾP — Parametric 3-Tier Standard (PDF Page 5)
# =============================================================================


def draw_detail_counter_front(
    msp,
    zone_x0: float,
    zone_y0: float,
    zone_w: float,
    zone_h: float,
    counter_len_mm: float = 3820.0,
    total_h_mm: float = 3100.0,
    layer_main: str = "NOITHAT",
    dim_layer: str = "DIM",
    text_layer: str = "TEXT",
) -> None:
    """Draw KT-07: Parametric Front Elevation of Kitchen Counter (PDF Page 5: 3 tiers, default H=3100)."""
    W = max(2000.0, round(counter_len_mm, 0))
    H = max(2600.0, min(4500.0, round(total_h_mm, 0)))
    k = min((zone_w * 0.48) / W, (zone_h * 0.60) / H)

    x0 = zone_x0 + (zone_w - W * k) * 0.46
    y0 = zone_y0 + zone_h * 0.20
    x1 = x0 + W * k
    y1 = y0 + H * k

    post_mm = 50.0
    base_h_mm = 800.0
    stone_t_mm = 40.0
    glass_h_mm = 1400.0
    top_band_mm = max(400.0, H - base_h_mm - glass_h_mm)
    menu_clear_mm = max(300.0, top_band_mm - 2.0 * post_mm)
    serve_open_h_mm = 360.0

    post = post_mm * k
    base_h = base_h_mm * k
    stone_t = stone_t_mm * k
    glass_h = glass_h_mm * k
    serve_open_h = serve_open_h_mm * k

    # Outer 50x50 steel frame
    _rect(msp, x0, y0, x1, y1, layer_main)
    # Inner vertical posts (50mm)
    _rect(msp, x0, y0, x0 + post, y1, layer_main)
    _rect(msp, x1 - post, y0, x1, y1, layer_main)
    # Top rail (50mm)
    _rect(msp, x0 + post, y1 - post, x1 - post, y1, layer_main)

    # Bottom rail of Menu band (50mm) at y0 + base_h + glass_h
    y_glass_top = y0 + base_h + glass_h
    _rect(msp, x0 + post, y_glass_top, x1 - post, y_glass_top + post, layer_main)

    # Base counter (H=800: 40mm stone top + 760mm body split 29% / 42% / 29%)
    _rect(msp, x0, y0 + base_h - stone_t, x1, y0 + base_h, layer_main)
    inner_w_mm = W - 80.0
    wing_mm = round(inner_w_mm * 0.29)
    mid_mm = int(round(inner_w_mm - 2.0 * wing_mm))
    wing_w = wing_mm * k
    mid_w = mid_mm * k
    _rect(msp, x0 + 40.0 * k, y0, x1 - 40.0 * k, y0 + base_h - stone_t, layer_main)
    msp.add_line((x0 + 40.0 * k + wing_w, y0), (x0 + 40.0 * k + wing_w, y0 + base_h - stone_t), dxfattribs={"layer": layer_main})
    msp.add_line((x0 + 40.0 * k + wing_w + mid_w, y0), (x0 + 40.0 * k + wing_w + mid_w, y0 + base_h - stone_t), dxfattribs={"layer": layer_main})

    # Serving window opening (center panel, height 360mm above stone counter)
    sx1 = x0 + 40.0 * k + wing_w
    sx2 = sx1 + mid_w
    sy_top = y0 + base_h + serve_open_h
    _rect(msp, sx1, y0 + base_h, sx2, sy_top, layer_main)
    # Horizontal glass divider line across top of serving opening
    msp.add_line((x0 + post, sy_top), (x1 - post, sy_top), dxfattribs={"layer": layer_main})

    # Glass hatch in glass area above base & around serving opening
    try:
        glass_poly = [
            (x0 + post, y0 + base_h),
            (sx1, y0 + base_h),
            (sx1, sy_top),
            (sx2, sy_top),
            (sx2, y0 + base_h),
            (x1 - post, y0 + base_h),
            (x1 - post, y_glass_top),
            (x0 + post, y_glass_top),
        ]
        h = msp.add_hatch(color=252, dxfattribs={"layer": "TH-Hatch 1"})
        h.set_pattern_fill("ANSI31", scale=max(8.0, 22.0 * k))
        h.paths.add_polyline_path(glass_poly, is_closed=True)
    except Exception:
        pass

    dim_txt = max(85.0, 100.0 * k)
    ch_lbl = max(92.0, 110.0 * k)
    ch_title = max(130.0, 155.0 * k)

    # Top horizontal dimensions (50 | W-100 | 50 and total W)
    _dim_h(msp, x0, x0 + post, y1, y1 + 170.0 * k, dim_layer, dim_txt * 0.85, "50")
    _dim_h(msp, x0 + post, x1 - post, y1, y1 + 170.0 * k, dim_layer, dim_txt, f"{int(W - 100)}")
    _dim_h(msp, x1 - post, x1, y1, y1 + 170.0 * k, dim_layer, dim_txt * 0.85, "50")
    _dim_h(msp, x0, x1, y1, y1 + 400.0 * k, dim_layer, dim_txt, f"{int(W)}")

    # Bottom horizontal dimensions (40 | wing | mid | wing | 40)
    _dim_h(msp, x0 + 40.0 * k, sx1, y0, y0 - 190.0 * k, dim_layer, dim_txt * 0.9, f"{int(wing_mm)}")
    _dim_h(msp, sx1, sx2, y0, y0 - 190.0 * k, dim_layer, dim_txt * 0.9, f"{int(mid_mm)}")
    _dim_h(msp, sx2, x1 - 40.0 * k, y0, y0 - 190.0 * k, dim_layer, dim_txt * 0.9, f"{int(wing_mm)}")
    _dim_h(msp, x0 + 40.0 * k, x1 - 40.0 * k, y0, y0 - 400.0 * k, dim_layer, dim_txt, f"{int(W - 80)}")

    # Right vertical dimensions (800 | 1400 | top_band and total H)
    _dim_v(msp, y0, y0 + base_h - stone_t, x1, x1 + 190.0 * k, dim_layer, dim_txt * 0.85, "760")
    _dim_v(msp, y0, y0 + base_h, x1, x1 + 360.0 * k, dim_layer, dim_txt, "800")
    _dim_v(msp, y0 + base_h, y_glass_top, x1, x1 + 360.0 * k, dim_layer, dim_txt, f"{int(glass_h_mm)}")
    _dim_v(msp, y_glass_top + post, y1 - post, x1, x1 + 190.0 * k, dim_layer, dim_txt * 0.85, f"{int(menu_clear_mm)}")
    _dim_v(msp, y_glass_top, y1, x1, x1 + 360.0 * k, dim_layer, dim_txt, f"{int(top_band_mm)}")
    _dim_v(msp, y0, y1, x1, x1 + 580.0 * k, dim_layer, dim_txt, f"{int(H)}")

    # Right callout leaders matching PDF Page 5
    y_menu_mid = 0.5 * (y_glass_top + post + y1 - post)
    _leader_note(msp, (x1 - 240 * k, y_menu_mid), (x1 + 650 * k, y_menu_mid), (x1 + 900 * k, y_menu_mid), "Menu tranh ảnh", ch_lbl, text_layer, dim_layer)
    _leader_note(msp, (x1 - post * 0.5, y_glass_top + post * 0.5), (x1 + 650 * k, y_glass_top + post * 0.5), (x1 + 900 * k, y_glass_top + post * 0.5), "Thép hộp 50x50", ch_lbl, text_layer, dim_layer)
    _leader_note(msp, (x1 - 240 * k, y0 + base_h + glass_h * 0.65), (x1 + 650 * k, y0 + base_h + glass_h * 0.65), (x1 + 900 * k, y0 + base_h + glass_h * 0.65), "Kính", ch_lbl, text_layer, dim_layer)
    _leader_note(msp, (0.5 * (sx1 + sx2), y0 + base_h + serve_open_h * 0.5), (x1 + 650 * k, y0 + base_h + serve_open_h * 0.5), (x1 + 900 * k, y0 + base_h + serve_open_h * 0.5), "Ra đồ", ch_lbl, text_layer, dim_layer)

    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, zone_y0 + zone_h * 0.06, f"MẶT CHÍNH QUẦY BẾP (L={int(W)} x H={int(H)}mm)", ch_title, text_layer)


# =============================================================================
# KT-08: MẶT BÊN QUẦY BẾP — Parametric 3-Tier + Kitchen Door (PDF Page 6)
# =============================================================================


def draw_detail_counter_side(
    msp,
    zone_x0: float,
    zone_y0: float,
    zone_w: float,
    zone_h: float,
    side_len_mm: float = 3600.0,
    total_h_mm: float = 3100.0,
    door_w_mm: float = 1200.0,
    layer_main: str = "NOITHAT",
    dim_layer: str = "DIM",
    text_layer: str = "TEXT",
) -> None:
    """Draw KT-08: Parametric Side Elevation of Kitchen Enclosure Frame (PDF Page 6)."""
    W = max(1800.0, round(side_len_mm, 0))
    H = max(2600.0, min(4500.0, round(total_h_mm, 0)))
    dw_mm = min(door_w_mm, 1200.0) if W >= 2200.0 else min(900.0, max(750.0, round(W * 0.45)))
    door_h_mm = min(2200.0, H - 500.0)

    k = min((zone_w * 0.46) / W, (zone_h * 0.60) / H)
    x0 = zone_x0 + (zone_w - W * k) * 0.50
    y0 = zone_y0 + zone_h * 0.19
    x1 = x0 + W * k
    y1 = y0 + H * k

    post_mm = 50.0
    bot_band_mm = 800.0   # 50 + 700 + 50
    glass_h_mm = max(1000.0, door_h_mm - bot_band_mm)  # 1400mm at door_h=2200
    top_band_mm = max(400.0, H - bot_band_mm - glass_h_mm)  # 900mm at H=3100

    post = post_mm * k
    bot_h = bot_band_mm * k
    glass_h = glass_h_mm * k
    y_bot_rail = y0 + bot_h
    y_top_rail = y0 + bot_h + glass_h

    # Split horizontal bays: Left bay | Door | Right bay (60/40 split if wide, else symmetric)
    rem_w_mm = max(200.0, W - dw_mm - 4.0 * post_mm)
    left_bay_mm = round(rem_w_mm * 0.62) if rem_w_mm >= 1200.0 else round(rem_w_mm * 0.5)
    right_bay_mm = max(100.0, int(round(rem_w_mm - left_bay_mm)))

    dx1 = x0 + post + left_bay_mm * k
    dx2 = dx1 + post + dw_mm * k

    # Outer frame & 4 vertical 50x50 steel posts
    _rect(msp, x0, y0, x1, y1, layer_main)
    _rect(msp, x0, y0, x0 + post, y1, layer_main)
    _rect(msp, dx1, y0, dx1 + post, y1, layer_main)
    _rect(msp, dx2, y0, dx2 + post, y1, layer_main)
    _rect(msp, x1 - post, y0, x1, y1, layer_main)

    # Top horizontal rail (50mm) & Transom rail at door head (y_top_rail)
    _rect(msp, x0 + post, y1 - post, x1 - post, y1, layer_main)
    _rect(msp, x0 + post, y_top_rail, x1 - post, y_top_rail + post, layer_main)

    # Bottom horizontal rails (50mm at floor + 50mm at y_bot_rail) on Left & Right wings (NOT across door!)
    _rect(msp, x0 + post, y0, dx1, y0 + post, layer_main)
    _rect(msp, x0 + post, y_bot_rail - post, dx1, y_bot_rail, layer_main)
    _rect(msp, dx2 + post, y0, x1 - post, y0 + post, layer_main)
    _rect(msp, dx2 + post, y_bot_rail - post, x1 - post, y_bot_rail, layer_main)

    # Door leaf frame inside opening (dx1+post .. dx2, y0 .. y_top_rail)
    d_in_x1 = dx1 + post + 15.0 * k
    d_in_x2 = dx2 - 15.0 * k
    _rect(msp, d_in_x1, y0, d_in_x2, y_top_rail - 15.0 * k, layer_main)
    # Center vertical split for compact double-leaf push door
    d_mid_x = 0.5 * (d_in_x1 + d_in_x2)
    msp.add_line((d_mid_x, y0), (d_mid_x, y_top_rail - 15.0 * k), dxfattribs={"layer": dim_layer})

    # Glass hatch in Left & Right glass bays
    for gx1, gx2 in [(x0 + post, dx1), (dx2 + post, x1 - post)]:
        if gx2 - gx1 > 20.0 * k:
            try:
                h = msp.add_hatch(color=252, dxfattribs={"layer": "TH-Hatch 1"})
                h.set_pattern_fill("ANSI31", scale=max(8.0, 22.0 * k))
                h.paths.add_polyline_path(
                    [(gx1, y_bot_rail), (gx2, y_bot_rail), (gx2, y_top_rail), (gx1, y_top_rail)],
                    is_closed=True,
                )
            except Exception:
                pass

    dim_txt = max(85.0, 100.0 * k)
    ch_lbl = max(92.0, 110.0 * k)
    ch_title = max(130.0, 155.0 * k)

    # Top horizontal dimensions (50 | left_bay | 50 | door_w | 50 | right_bay | 50 and total W)
    _dim_h(msp, x0 + post, dx1, y1, y1 + 170.0 * k, dim_layer, dim_txt * 0.9, f"{int(left_bay_mm)}")
    _dim_h(msp, dx1 + post, dx2, y1, y1 + 170.0 * k, dim_layer, dim_txt * 0.9, f"{int(dw_mm)}")
    _dim_h(msp, dx2 + post, x1 - post, y1, y1 + 170.0 * k, dim_layer, dim_txt * 0.9, f"{int(right_bay_mm)}")
    _dim_h(msp, x0, x1, y1, y1 + 400.0 * k, dim_layer, dim_txt, f"{int(W)}")

    # Door height dimension inside door opening
    _dim_v(msp, y0, y_top_rail, d_mid_x, d_mid_x - 80.0 * k, dim_layer, dim_txt * 0.9, f"{int(door_h_mm)}")

    # Right vertical dimensions (700 | 1400 | 800 and total H)
    _dim_v(msp, y0 + post, y_bot_rail - post, x1, x1 + 220.0 * k, dim_layer, dim_txt * 0.9, f"{int(bot_band_mm - 2 * post_mm)}")
    _dim_v(msp, y_bot_rail, y_top_rail, x1, x1 + 220.0 * k, dim_layer, dim_txt * 0.9, f"{int(glass_h_mm)}")
    _dim_v(msp, y_top_rail + post, y1 - post, x1, x1 + 220.0 * k, dim_layer, dim_txt * 0.9, f"{int(top_band_mm - 2 * post_mm)}")
    _dim_v(msp, y0, y1, x1, x1 + 480.0 * k, dim_layer, dim_txt, f"{int(H)}")

    # Right callout leaders matching PDF Page 6
    y_top_mid = 0.5 * (y_top_rail + post + y1 - post)
    y_glass_mid = 0.5 * (y_bot_rail + y_top_rail)
    y_bot_mid = 0.5 * (y0 + post + y_bot_rail - post)
    _leader_note(msp, (x1 - 220 * k, y_top_mid), (x1 + 560 * k, y_top_mid), (x1 + 820 * k, y_top_mid), "Dán decal cam", ch_lbl, text_layer, dim_layer)
    _leader_note(msp, (x1 - 220 * k, y_glass_mid), (x1 + 560 * k, y_glass_mid), (x1 + 820 * k, y_glass_mid), "Kính cường lực", ch_lbl, text_layer, dim_layer)
    _leader_note(msp, (x1 - 220 * k, y_bot_mid), (x1 + 560 * k, y_bot_mid), (x1 + 820 * k, y_bot_mid), "Dán decal cam", ch_lbl, text_layer, dim_layer)
    _leader_note(msp, (d_mid_x, y0 + 1100 * k), (x0 - 110 * k, y0 + 1100 * k), (x0 - 240 * k, y0 + 1100 * k), f"Cửa bếp {int(dw_mm)}x{int(door_h_mm)}\n(Dán decal cam)", ch_lbl * 0.92, text_layer, dim_layer, align_right=True)

    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, zone_y0 + zone_h * 0.06, f"MẶT BÊN QUẦY BẾP (L={int(W)} x H={int(H)}mm)", ch_title, text_layer)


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


# =============================================================================
# KT-12: BÀN THU NGÂN — 3 Orthographic Views (PDF Page 10)
# =============================================================================


def draw_detail_cashier_desk(
    msp,
    zone_x0: float,
    zone_y0: float,
    zone_w: float,
    zone_h: float,
    desk_w_mm: float = 1000.0,
    desk_d_mm: float = 600.0,
    desk_h_mm: float = 1000.0,
    layer_main: str = "NOITHAT",
    dim_layer: str = "DIM",
    text_layer: str = "TEXT",
) -> None:
    """Draw KT-12: Cashier Desk (MẶT TRONG, MẶT CẮT, MẶT BẰNG — 1000x600xH1000, PDF Page 10)."""
    W = max(800.0, round(desk_w_mm, 0))
    D = max(500.0, round(desk_d_mm, 0))
    H = max(900.0, round(desk_h_mm, 0))
    t_mm = 17.0
    desk_top_mm = 750.0
    lip_h_mm = H - desk_top_mm - t_mm  # 233mm at H=1000
    drawer_h_mm = 150.0  # 133 clear + 17 bottom
    knee_h_mm = desk_top_mm - drawer_h_mm  # 600mm
    ledge_d_mm = 200.0
    work_d_mm = D - ledge_d_mm  # 400mm

    k = min((zone_w * 0.34) / W, (zone_h * 0.36) / H)
    t = t_mm * k
    dim_txt = max(52.0, 48.0 * k)
    ch_lbl = max(65.0, 62.0 * k)
    ch_title = max(110.0, 100.0 * k)

    # 1. Top-Left: MẶT TRONG (Inner Elevation: W x H)
    ix0 = zone_x0 + zone_w * 0.22
    iy0 = zone_y0 + zone_h * 0.50
    ix1 = ix0 + W * k
    iy1 = iy0 + H * k
    _rect(msp, ix0, iy0, ix1, iy1, layer_main)
    # Left & Right 17mm vertical panels
    _rect(msp, ix0, iy0, ix0 + t, iy1, layer_main)
    _rect(msp, ix1 - t, iy0, ix1, iy1, layer_main)
    # Top cap (17mm) & Desk surface (17mm at 750)
    _rect(msp, ix0 + t, iy1 - t, ix1 - t, iy1, layer_main)
    y_desk = iy0 + desk_top_mm * k
    _rect(msp, ix0 + t, y_desk - t, ix1 - t, y_desk, layer_main)
    # 2 drawers below desk top (height 150mm)
    y_drw_bot = y_desk - drawer_h_mm * k
    mid_ix = 0.5 * (ix0 + ix1)
    _rect(msp, ix0 + t, y_drw_bot, mid_ix, y_desk - t, layer_main)
    _rect(msp, mid_ix, y_drw_bot, ix1 - t, y_desk - t, layer_main)
    # Drawer V-pull symbols matching PDF Page 10
    msp.add_line((ix0 + t, y_desk - t), (0.5 * (ix0 + t + mid_ix), y_drw_bot), dxfattribs={"layer": dim_layer})
    msp.add_line((mid_ix, y_desk - t), (0.5 * (ix0 + t + mid_ix), y_drw_bot), dxfattribs={"layer": dim_layer})
    msp.add_line((mid_ix, y_desk - t), (0.5 * (mid_ix + ix1 - t), y_drw_bot), dxfattribs={"layer": dim_layer})
    msp.add_line((ix1 - t, y_desk - t), (0.5 * (mid_ix + ix1 - t), y_drw_bot), dxfattribs={"layer": dim_layer})

    bay_mm = int(round((W - 2.0 * t_mm) / 2.0))
    _dim_h(msp, ix0 + t, mid_ix, iy1, iy1 + 95.0 * k, dim_layer, dim_txt * 0.85, f"{bay_mm}")
    _dim_h(msp, mid_ix, ix1 - t, iy1, iy1 + 95.0 * k, dim_layer, dim_txt * 0.85, f"{bay_mm}")
    _dim_h(msp, ix0, ix1, iy1, iy1 + 210.0 * k, dim_layer, dim_txt, f"{int(W)}")
    _dim_v(msp, iy0, y_desk, ix0, ix0 - 110.0 * k, dim_layer, dim_txt * 0.85, f"{int(desk_top_mm)}")
    _dim_v(msp, y_desk, iy1 - t, ix0, ix0 - 110.0 * k, dim_layer, dim_txt * 0.85, f"{int(lip_h_mm)}")
    _dim_v(msp, iy0, iy1, ix0, ix0 - 240.0 * k, dim_layer, dim_txt, f"{int(H)}")
    _sheet_subtitle(msp, 0.5 * (ix0 + ix1), iy0 - 115.0 * k, "MẶT TRONG", ch_lbl * 1.05, text_layer)

    # 2. Top-Right: MẶT CẮT (Cross Section: D x H)
    sx0 = ix1 + zone_w * 0.16
    sy0 = iy0
    sx1 = sx0 + D * k
    sy1 = iy1
    x_ledge = sx0 + ledge_d_mm * k
    # Front vertical wall (17mm)
    _rect(msp, sx0, sy0, sx0 + t, sy1, layer_main)
    # Upper privacy ledge box (200mm deep x 250mm tall)
    _rect(msp, sx0 + t, sy1 - t, x_ledge, sy1, layer_main)
    _rect(msp, x_ledge - t, y_desk, x_ledge, sy1, layer_main)
    # Work surface & drawer box (full 600mm deep)
    _rect(msp, sx0 + t, y_desk - t, sx1, y_desk, layer_main)
    _rect(msp, sx0 + t, y_drw_bot, sx1 - t, y_desk - t, layer_main)
    # Back/side vertical leg profile (17mm at sx1)
    _rect(msp, sx1 - t, sy0, sx1, y_desk, layer_main)

    _dim_h(msp, sx0, x_ledge, sy1, sy1 + 110.0 * k, dim_layer, dim_txt * 0.9, f"{int(ledge_d_mm)}")
    _dim_h(msp, x_ledge, sx1, sy1, sy1 + 110.0 * k, dim_layer, dim_txt * 0.9, f"{int(work_d_mm)}")
    _dim_h(msp, sx0, sx1, sy0, sy0 - 95.0 * k, dim_layer, dim_txt, f"{int(D)}")
    _dim_v(msp, sy0, y_drw_bot, sx1, sx1 + 110.0 * k, dim_layer, dim_txt * 0.85, f"{int(knee_h_mm)}")
    _dim_v(msp, y_drw_bot, y_desk, sx1, sx1 + 110.0 * k, dim_layer, dim_txt * 0.85, f"{int(drawer_h_mm)}")
    _dim_v(msp, y_desk, sy1 - t, sx1, sx1 + 110.0 * k, dim_layer, dim_txt * 0.85, f"{int(lip_h_mm)}")
    _dim_v(msp, sy0, sy1, sx1, sx1 + 240.0 * k, dim_layer, dim_txt, f"{int(H)}")
    _sheet_subtitle(msp, 0.5 * (sx0 + sx1), sy0 - 185.0 * k, "MẶT CẮT", ch_lbl * 1.05, text_layer)

    # 3. Bottom-Left: MẶT BẰNG (Plan: W x D)
    px0 = ix0
    py0 = zone_y0 + zone_h * 0.16
    px1 = px0 + W * k
    py1 = py0 + D * k
    _rect(msp, px0, py0, px1, py1, layer_main)
    msp.add_line((px0, py1 - ledge_d_mm * k), (px1, py1 - ledge_d_mm * k), dxfattribs={"layer": layer_main})
    _dim_h(msp, px0, px1, py1, py1 + 100.0 * k, dim_layer, dim_txt, f"{int(W)}")
    _dim_v(msp, py0, py1 - ledge_d_mm * k, px0, px0 - 110.0 * k, dim_layer, dim_txt * 0.85, f"{int(work_d_mm)}")
    _dim_v(msp, py1 - ledge_d_mm * k, py1, px0, px0 - 110.0 * k, dim_layer, dim_txt * 0.85, f"{int(ledge_d_mm)}")
    _dim_v(msp, py0, py1, px0, px0 - 240.0 * k, dim_layer, dim_txt, f"{int(D)}")
    _sheet_subtitle(msp, 0.5 * (px0 + px1), py0 - 115.0 * k, "MẶT BẰNG", ch_lbl * 1.05, text_layer)

    _sheet_subtitle(msp, zone_x0 + zone_w * 0.5, zone_y0 + zone_h * 0.05, f"BÀN THU NGÂN ({int(W)}x{int(D)}xH{int(H)} — VÁN DÀY 17)", ch_title, text_layer)
