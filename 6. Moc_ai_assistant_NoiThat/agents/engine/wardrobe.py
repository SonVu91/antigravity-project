"""Biên dịch hệ Tủ Áo & Phòng ngủ (MỘC v6 — Kế thừa lõi 3ds Max + Chuẩn xưởng 02_tu_ao.md).

Hỗ trợ đầy đủ:
- 3 kiểu Kệ bo cong đầu hồi thật bằng EXTRUDED_POLY (24 đoạn cong mượt):
  1. `OPEN_CURVED`: Bo cong hở 4–6 đợt có LED âm đợt (mẫu xưởng Tu TT).
  2. `SOLID_FULL`: Bo cong đặc nền → trần + hộc đáy cánh mở/3 ngăn kéo (3ds Max).
  3. `CUTOUT_MID`: Bo cong hở giữa + đáy đặc (cánh mở khe 25 vát / 3 ngăn kéo) + khối trên bo cong (3ds Max).
- Hệ cánh mở (`HINGED`, sâu 600mm) & Hệ cánh lùa (`SLIDING`, sâu 650mm, khấu ray 85mm + ray trên/dưới + cánh lồng).
- Nẹp tường trái / phải (`left_wall_filler`, `right_wall_filler`).
- Bật / tắt Tủ kịch trần (`wardrobe_full_height`) + chọn cánh trên (`BEVELED_45` / `HANDLE`).
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from agents.engine.core import (
    CompileContext,
    _apply_flush_outer_end_panels,
    _compile_tier,
    _make_beveled_door_45,
    _make_box,
)
from agents.schemas import MepPoint, ModuleSpec, OpeningSymbol, PartIR, Point3D, Size3D


# ---------------------------------------------------------------------------
# Hình học 2D bo cong thật (EXTRUDED_POLY, 24 segments mượt trên SketchUp)
# ---------------------------------------------------------------------------

def _make_rounded_rect_2d(
    w: float,
    d: float,
    radius: float,
    round_right: bool = True,
    segments: int = 24,
) -> List[Tuple[float, float]]:
    """Đa giác 2D hình chữ nhật (0..w, 0..d) bo cung tròn bán kính `radius` ở góc trước-ngoài."""
    r = max(10.0, min(float(radius), w * 0.85, d * 0.49))
    seg = max(8, int(segments))
    pts: List[Tuple[float, float]] = [(0.0, 0.0), (round(w, 3), 0.0)]
    if round_right:
        cx = w - r
        cy = d - r
        for k in range(seg + 1):
            ang = (math.pi / 2.0) * (k / seg)
            pts.append((round(cx + r * math.cos(ang), 3), round(cy + r * math.sin(ang), 3)))
        pts.append((0.0, round(d, 3)))
    else:
        pts.append((round(w, 3), round(d, 3)))
        cx = r
        cy = d - r
        for k in range(seg + 1):
            ang = (math.pi / 2.0) + (math.pi / 2.0) * (k / seg)
            pts.append((round(cx + r * math.cos(ang), 3), round(cy + r * math.sin(ang), 3)))
    return pts


def _make_curved_l_shell_2d(
    w: float,
    d: float,
    radius: float,
    thickness: float,
    round_right: bool = True,
    segments: int = 24,
) -> List[Tuple[float, float]]:
    """Đa giác vỏ bo đặc dày `thickness` chạy kín mặt trước vòng qua cung tròn bán kính `radius`."""
    max_r = max(12.0, min(w * 0.85, d * 0.45))
    r = max(12.0, min(float(radius), max_r))
    t_eff = max(2.0, min(float(thickness), max(2.0, r - 4.0)))
    r_in = max(4.0, r - t_eff)
    seg = max(8, int(segments))

    pts_right: List[Tuple[float, float]] = []
    cx = w - r
    cy = d - r
    for k in range(seg + 1):
        ang = (math.pi / 2.0) * (k / seg)
        pts_right.append((round(cx + r * math.cos(ang), 3), round(cy + r * math.sin(ang), 3)))
    if cx > 1e-3:
        pts_right.append((0.0, round(d, 3)))
        pts_right.append((0.0, round(d - t_eff, 3)))
    for k in range(seg, -1, -1):
        ang = (math.pi / 2.0) * (k / seg)
        pts_right.append((round(cx + r_in * math.cos(ang), 3), round(cy + r_in * math.sin(ang), 3)))

    if round_right:
        return pts_right
    return [(round(w - px, 3), py) for px, py in reversed(pts_right)]


def _make_extruded_xy(
    part_id: str,
    module_id: Optional[str],
    group: str,
    role: str,
    material_group: str,
    x: float,
    y: float,
    z: float,
    w: float,
    d: float,
    h: float,
    outer_2d: List[Tuple[float, float]],
    opening_symbol: Optional[OpeningSymbol] = None,
) -> PartIR:
    return PartIR(
        id=part_id,
        module_id=module_id,
        group=group,
        role=role,
        material_group=material_group,
        geom_type="EXTRUDED_POLY",
        origin=Point3D(x=round(x, 2), y=round(y, 2), z=round(z, 2)),
        size=Size3D(w=round(w, 2), d=round(d, 2), h=round(h, 2)),
        pivot_mode="MIN_CORNER",
        extrude_plane="XY",
        outer_2d=outer_2d,
        thickness=round(h, 2),
        opening_symbol=opening_symbol,
        skp_export=True,
    )


# ---------------------------------------------------------------------------
# Dựng Kệ bo cong đầu hồi thật (3 kiểu: OPEN_CURVED | SOLID_FULL | CUTOUT_MID)
# ---------------------------------------------------------------------------

def _compile_curved_end_shelf(
    mod: ModuleSpec,
    x0: float,
    d_outer: float,
    plinth_h: float,
    lower_z0: float,
    lower_z1: float,
    upper_z1: float,
    total_h: float,
    top_filler_h: float,
    is_full_height: bool,
    round_right: bool,
    ctx: CompileContext,
) -> List[PartIR]:
    t = ctx.board_t
    bt = ctx.back_t
    back_recess = ctx.back_recess
    gap = ctx.door_gap
    fg = ctx.finger_gap
    w = float(mod.width)
    ov = dict(mod.module_overrides or {})

    style = str(
        ov.get("rounded_style")
        or getattr(ctx.spec.overrides, "wardrobe_rounded_style", "OPEN_CURVED")
        or "OPEN_CURVED"
    ).strip().upper()
    if style not in {"OPEN_CURVED", "SOLID_FULL", "CUTOUT_MID"}:
        style = "OPEN_CURVED"

    raw_r = ov.get("rounded_radius", getattr(ctx.spec.overrides, "wardrobe_rounded_radius", 120.0))
    radius = max(30.0, min(float(raw_r or 120.0), w * 0.85, d_outer * 0.45))

    raw_lh = ov.get("rounded_lower_height", getattr(ctx.spec.overrides, "wardrobe_rounded_lower_height", 850.0))
    lower_span = max(300.0, lower_z1 - lower_z0)
    closed_bot_h = max(400.0, min(float(raw_lh or 850.0), max(400.0, lower_span - 350.0)))

    lower_mode = str(
        ov.get("rounded_lower_mode")
        or getattr(ctx.spec.overrides, "wardrobe_rounded_lower_mode", "HINGED_BEVELED")
        or "HINGED_BEVELED"
    ).strip().upper()
    if lower_mode not in {"HINGED_BEVELED", "DRAWERS_3"}:
        lower_mode = "HINGED_BEVELED"

    levels = max(3, min(7, int(ov.get("levels", getattr(ctx.spec.overrides, "wardrobe_end_shelf_levels", 5)) or 5)))
    led_mode = str(getattr(ctx.spec.overrides, "wardrobe_led_mode", "HORIZONTAL") or "HORIZONTAL").strip().upper()
    has_led = led_mode in {"HORIZONTAL", "BOTH"} and w > 120.0

    group = "WARDROBE_LOWER"
    parts: List[PartIR] = []
    poly_full = _make_rounded_rect_2d(w, d_outer, radius, round_right=round_right, segments=24)
    poly_plinth = _make_rounded_rect_2d(w, max(60.0, d_outer - t), radius, round_right=round_right, segments=24)
    shell_poly = _make_curved_l_shell_2d(w, d_outer, radius, t, round_right=round_right, segments=24)

    body_top_z = upper_z1 if is_full_height else lower_z1
    # Lưng sát tường của khối bo cong là TẤM HỒI ĐỨNG 17mm (MDF_CANH), không dùng hậu 8mm
    y_in = t
    back_panel_top_z = (total_h - t) if (is_full_height and top_filler_h > t) else body_top_z
    parts.append(
        _make_box(
            part_id=f"{mod.id}_BACK",
            module_id=mod.id,
            group=group,
            role="SIDE_BACK_17",
            material_group="MDF_CANH",
            x=x0,
            y=0.0,
            z=0.0,
            w=w,
            d=t,
            h=back_panel_top_z,
        )
    )

    if style == "OPEN_CURVED":
        # Kiểu 1: Kệ bo cong hở toàn bộ 4–6 đợt có LED âm đợt (mẫu xưởng Tu TT)
        if plinth_h > 0.0:
            parts.append(
                _make_extruded_xy(
                    f"{mod.id}_CURVED_PLINTH", mod.id, group, "PLINTH", "MDF_CANH",
                    x0, t, 0.0, w, max(60.0, d_outer - 2.0 * t), plinth_h,
                    _make_rounded_rect_2d(w, max(60.0, d_outer - 2.0 * t), radius, round_right=round_right, segments=24),
                )
            )
        # Đáy bo cong (bắt đầu sau tấm hồi lưng 17mm -> 0 va chạm AABB)
        poly_open_in = _make_rounded_rect_2d(w, max(60.0, d_outer - t), radius, round_right=round_right, segments=24)
        parts.append(
            _make_extruded_xy(
                f"{mod.id}_CURVED_BOTTOM", mod.id, group, "BOTTOM_PANEL", "MDF_CANH",
                x0, t, lower_z0, w, max(60.0, d_outer - t), t, poly_open_in,
            )
        )
        # Các đợt hở bo cong trong khối dưới
        inner_z0 = lower_z0 + t
        inner_z1 = lower_z1 - t
        step_h = (inner_z1 - inner_z0) / (levels + 1)
        for idx in range(1, levels + 1):
            sz = inner_z0 + idx * step_h - 0.5 * t
            if sz <= inner_z0 + 40.0 or sz + t >= inner_z1 - 40.0:
                continue
            parts.append(
                _make_extruded_xy(
                    f"{mod.id}_CURVED_SHELF_{idx}", mod.id, group, "CURVED_SHELF", "MDF_CANH",
                    x0, t, sz, w, max(60.0, d_outer - t), t, poly_open_in,
                )
            )
            if has_led:
                led_w = max(40.0, w - max(radius * 0.5, 50.0))
                led_x = x0 + 20.0 if round_right else (x0 + w - 20.0 - led_w)
                parts.append(
                    _make_box(
                        f"{mod.id}_LED_SHELF_{idx}", mod.id, group, "LED_STRIP_UNDER", "LED_GAM_TU",
                        led_x, max(y_in + 20.0, d_outer - radius - 40.0), sz - 7.0, led_w, 18.0, 7.0,
                    )
                )
        # Tấm ngăn tầng tại lower_z1 (role TOP_PANEL để số lượng CURVED_SHELF khớp chính xác levels)
        parts.append(
            _make_extruded_xy(
                f"{mod.id}_CURVED_LOWER_TOP", mod.id, group, "TOP_PANEL", "MDF_CANH",
                x0, t, lower_z1 - t, w, max(60.0, d_outer - t), t, poly_open_in,
            )
        )
        if is_full_height:
            parts.append(
                _make_extruded_xy(
                    f"{mod.id}_CURVED_UPPER_TOP", mod.id, "WARDROBE_UPPER", "TOP_PANEL", "MDF_CANH",
                    x0, t, upper_z1 - t, w, max(60.0, d_outer - t), t, poly_open_in,
                )
            )
            if top_filler_h > t:
                parts.append(
                    _make_extruded_xy(
                        f"{mod.id}_CURVED_TOP_FILLER", None, "WARDROBE_UPPER", "TOP_FILLER", "MDF_CANH",
                        x0, 0.0, upper_z1, w, d_outer, top_filler_h - t, shell_poly,
                    )
                )
                parts.append(
                    _make_extruded_xy(
                        f"{mod.id}_CURVED_TOP_FILLER_CAP", None, "WARDROBE_UPPER", "TOP_FILLER", "MDF_CANH",
                        x0, 0.0, total_h - t, w, d_outer, t, poly_full,
                    )
                )
        return parts

    # Kiểu 2 (SOLID_FULL) & Kiểu 3 (CUTOUT_MID) — Chuẩn xưởng & Ảnh mẫu 4–5 (0 khe hở, 0 răng cưa)
    y_stop_curve = max(y_in + 60.0, d_outer - radius - t)
    d_sq = max(40.0, y_stop_curve - y_in)
    cover_x = (x0 + w - t) if round_right else x0
    in_x = x0 if round_right else (x0 + t)
    in_w = max(40.0, w - t)
    side_y0 = y_in + gap
    side_d = max(40.0, y_stop_curve - y_in - 2.0 * gap)
    stop_h = 60.0
    x_stop = (
        max(x0, cover_x - fg - t)
        if round_right
        else min(x0 + w - t, cover_x + t + fg)
    )
    clamp_x = x0 if round_right else (x0 + w - t)
    clamp_y = y_stop_curve + t
    clamp_d = max(0.0, min(70.0, (d_outer - t) - clamp_y))
    plinth_side_x = (cover_x - t) if round_right else (x0 + t)

    if style == "SOLID_FULL":
        # Vỏ bo cong đặc nguyên tấm lao từ sàn Z=0 lên hết thân tủ
        parts.append(
            _make_extruded_xy(
                f"{mod.id}_ROUNDED_FRONT_POST", mod.id, group, "ROUNDED_FRONT_POST", "MDF_CANH",
                x0, 0.0, 0.0, w, d_outer, body_top_z, shell_poly,
            )
        )
        # Tấm đứng chắn sau cung bo (từ sàn lên hết thân tủ, khép kín khe chân)
        parts.append(
            _make_box(
                f"{mod.id}_ROUNDED_CURVE_BACKING", mod.id, group, "ROUNDED_CURVE_BACKING", "MDF_THUNG",
                x0, y_stop_curve, 0.0, w, t, body_top_z,
            )
        )
        # Thanh kẹp hông đứng (sâu <= 70mm) dừng đúng dưới phào trần (không thò lên nóc)
        if clamp_d >= 18.0:
            parts.append(
                _make_box(
                    f"{mod.id}_ROUNDED_SIDE_CLAMP", mod.id, group, "ROUNDED_SIDE_CLAMP", "MDF_THUNG",
                    clamp_x, clamp_y, 0.0, t, clamp_d, body_top_z,
                )
            )
        # Len chân thụt gọn 17mm sau mặt cánh hông (không lòi bậc răng cưa ở góc chân)
        if plinth_h > 0.0:
            parts.append(
                _make_box(
                    f"{mod.id}_ROUNDED_PLINTH_SIDE", None, group, "PLINTH", "MDF_THUNG",
                    plinth_side_x, y_in, 0.0, t, d_sq, plinth_h,
                )
            )
        # Đáy & nắp hộc đáy đặc thu gọn lọt sau cánh hông -> cánh hông phủ đẹp kín cạnh đáy
        parts.append(
            _make_box(
                f"{mod.id}_LOW_BOTTOM", mod.id, group, "BOTTOM_PANEL", "MDF_THUNG",
                in_x, y_in, lower_z0, in_w, d_sq, t,
            )
        )
        parts.append(
            _make_box(
                f"{mod.id}_CLOSED_BOT_TOP", mod.id, group, "SHELF", "MDF_CANH",
                x0, y_in, lower_z0 + closed_bot_h - t, w, d_sq, t,
            )
        )
    else:
        # CUTOUT_MID: Vỏ bo cong đặc phần đáy + giữa hở bo cong + trên đặc bo cong
        bot_shell_h = lower_z0 + closed_bot_h
        parts.append(
            _make_extruded_xy(
                f"{mod.id}_ROUNDED_BOT_SHELL", mod.id, group, "ROUNDED_FRONT_POST", "MDF_CANH",
                x0, 0.0, 0.0, w, d_outer, bot_shell_h, shell_poly,
            )
        )
        parts.append(
            _make_box(
                f"{mod.id}_ROUNDED_BOT_BACKING", mod.id, group, "ROUNDED_CURVE_BACKING", "MDF_THUNG",
                x0, y_stop_curve, 0.0, w, t, bot_shell_h,
            )
        )
        if plinth_h > 0.0:
            parts.append(
                _make_box(
                    f"{mod.id}_ROUNDED_PLINTH_SIDE", None, group, "PLINTH", "MDF_THUNG",
                    plinth_side_x, y_in, 0.0, t, d_sq, plinth_h,
                )
            )
        if is_full_height and upper_z1 > lower_z1 + t:
            parts.append(
                _make_extruded_xy(
                    f"{mod.id}_ROUNDED_TOP_SHELL", mod.id, "WARDROBE_UPPER", "ROUNDED_FRONT_POST", "MDF_CANH",
                    x0, 0.0, lower_z1, w, d_outer, upper_z1 - lower_z1, shell_poly,
                )
            )
            parts.append(
                _make_box(
                    f"{mod.id}_ROUNDED_TOP_BACKING", mod.id, "WARDROBE_UPPER", "ROUNDED_CURVE_BACKING", "MDF_THUNG",
                    x0, y_stop_curve, lower_z1, w, t, upper_z1 - lower_z1,
                )
            )
        parts.append(
            _make_box(
                f"{mod.id}_LOW_BOTTOM", mod.id, group, "BOTTOM_PANEL", "MDF_THUNG",
                in_x, y_in, lower_z0, in_w, d_sq, t,
            )
        )
        parts.append(
            _make_box(
                f"{mod.id}_CLOSED_BOT_TOP", mod.id, group, "SHELF", "MDF_CANH",
                x0, y_in, lower_z0 + closed_bot_h - t, w, d_sq, t,
            )
        )

    # Hộc đáy đặc: Cánh mở khe 26 vát hoặc 3 ngăn kéo mở phía hông ngoài (phủ cạnh đáy, khe 2.5mm chuẩn)
    z_cap_bot = lower_z0 + closed_bot_h - t
    if lower_mode == "DRAWERS_3":
        drw_h = max(60.0, (z_cap_bot - lower_z0 - 3.0 * fg) / 3.0)
        for i_drw in range(3):
            z_drw = lower_z0 + gap + i_drw * (drw_h + fg)
            if z_drw + drw_h > z_cap_bot - 1.0:
                drw_h = max(40.0, (z_cap_bot - 1.0) - z_drw)
            parts.append(
                _make_box(
                    f"{mod.id}_ROUNDED_DRW_{i_drw + 1}", mod.id, group, "ROUNDED_LOWER_DRAWER", "MDF_CANH",
                    cover_x, side_y0, z_drw, t, side_d, drw_h,
                    opening_symbol=OpeningSymbol(swing_dir="DRAWER", hinge_side="NONE", drawer_count=1),
                )
            )
            z_stop_top = min(z_drw + drw_h + fg, z_cap_bot)
            if z_stop_top - stop_h >= lower_z0 + t:
                parts.append(
                    _make_box(
                        f"{mod.id}_ROUNDED_DRW_{i_drw + 1}_STOP", mod.id, group, "DRAWER_FACE_STOP", "MDF_THUNG",
                        x_stop, side_y0, z_stop_top - stop_h, t, side_d, stop_h,
                    )
                )
    else:
        door_z0 = lower_z0 + gap
        door_h = max(60.0, (z_cap_bot - fg) - door_z0)
        parts.append(
            _make_box(
                f"{mod.id}_ROUNDED_BOT_COVER", mod.id, group, "ROUNDED_LOWER_COVER", "MDF_CANH",
                cover_x, side_y0, door_z0, t, side_d, door_h,
                opening_symbol=OpeningSymbol(swing_dir="RIGHT" if round_right else "LEFT", hinge_side="LEFT" if round_right else "RIGHT", door_count=1),
            )
        )
        if z_cap_bot - stop_h >= lower_z0 + t:
            parts.append(
                _make_box(
                    f"{mod.id}_ROUNDED_BOT_STOP", mod.id, group, "DRAWER_FACE_STOP", "MDF_THUNG",
                    x_stop, side_y0, z_cap_bot - stop_h, t, side_d, stop_h,
                )
            )

    # Phần giữa hở (từ lower_z0 + closed_bot_h lên lower_z1): chia đợt + LED
    mid_z0 = lower_z0 + closed_bot_h
    mid_z1 = lower_z1 if (is_full_height and upper_z1 > lower_z1 + t) else (lower_z1 - t)
    mid_levels = max(2, min(5, levels - 1))
    if mid_z1 - mid_z0 > 240.0:
        mid_step = (mid_z1 - mid_z0) / (mid_levels + 1)
        poly_cut_shelf = _make_rounded_rect_2d(w, max(60.0, d_outer - t), radius, round_right=round_right, segments=24)
        for idx in range(1, mid_levels + 1):
            sz = mid_z0 + idx * mid_step - 0.5 * t
            if style == "SOLID_FULL":
                parts.append(
                    _make_box(
                        f"{mod.id}_MID_SHELF_{idx}", mod.id, group, "SHELF", "MDF_CANH",
                        x0, y_in, sz, w, d_sq, t,
                    )
                )
            else:
                parts.append(
                    _make_extruded_xy(
                        f"{mod.id}_CURVED_MID_SHELF_{idx}", mod.id, group, "CURVED_SHELF", "MDF_CANH",
                        x0, t, sz, w, max(60.0, d_outer - t), t, poly_cut_shelf,
                    )
                )
            if has_led:
                led_w = max(40.0, w - max(radius * 0.5, 50.0))
                led_x = x0 + 20.0 if round_right else (x0 + w - 20.0 - led_w)
                parts.append(
                    _make_box(
                        f"{mod.id}_LED_MID_{idx}", mod.id, group, "LED_STRIP_UNDER", "LED_GAM_TU",
                        led_x, max(y_in + 20.0, y_stop_curve - 35.0), sz - 7.0, led_w, 18.0, 7.0,
                    )
                )

    # Khoang trên kịch trần (đáy tầng trên bằng mặt ngoài + cánh hông phủ cạnh nóc trên, khe 2.5mm + khe móc 26mm)
    if is_full_height and upper_z1 > lower_z1 + t:
        upper_span = upper_z1 - lower_z1
        parts.append(
            _make_box(
                f"{mod.id}_ROUNDED_UPP_BOTTOM", mod.id, "WARDROBE_UPPER", "BOTTOM_PANEL", "MDF_CANH",
                x0, y_in, lower_z1, w, d_sq, t,
            )
        )
        parts.append(
            _make_box(
                f"{mod.id}_CURVED_TOP_PANEL", mod.id, "WARDROBE_UPPER", "TOP_PANEL", "MDF_CANH",
                in_x, y_in, upper_z1 - t, in_w, d_sq, t,
            )
        )
        top_door_z0 = lower_z1 + t + fg
        top_door_h = max(40.0, (upper_z1 - gap) - top_door_z0)
        parts.append(
            _make_box(
                f"{mod.id}_ROUNDED_TOP_COVER", mod.id, "WARDROBE_UPPER", "ROUNDED_TOP_COVER", "MDF_CANH",
                cover_x, side_y0, top_door_z0, t, side_d, top_door_h,
                opening_symbol=OpeningSymbol(swing_dir="RIGHT" if round_right else "LEFT", hinge_side="LEFT" if round_right else "RIGHT", door_count=1),
            )
        )
        if upper_span > 2.0 * t + stop_h:
            parts.append(
                _make_box(
                    f"{mod.id}_ROUNDED_TOP_STOP", mod.id, "WARDROBE_UPPER", "DRAWER_FACE_STOP", "MDF_THUNG",
                    x_stop, side_y0, lower_z1 + t, t, side_d, stop_h,
                )
            )
    else:
        parts.append(
            _make_box(
                f"{mod.id}_CURVED_TOP_PANEL", mod.id, group, "TOP_PANEL", "MDF_CANH",
                x0, y_in, body_top_z - t, w, d_sq, t,
            )
        )

    # Phào trần bo cong kín 100% không hở khe (vỏ phào đứng + hông phào + NẮP BO CONG NGUYÊN TẤM EXTRUDED_POLY trên đỉnh)
    if is_full_height and top_filler_h > t:
        filler_wall_h = top_filler_h - t
        parts.append(
            _make_extruded_xy(
                f"{mod.id}_ROUNDED_TOP_FILLER", None, "WARDROBE_UPPER", "TOP_FILLER", "MDF_CANH",
                x0, 0.0, body_top_z, w, d_outer, filler_wall_h, shell_poly,
            )
        )
        parts.append(
            _make_box(
                f"{mod.id}_ROUNDED_TOP_FILLER_SIDE", None, "WARDROBE_UPPER", "TOP_FILLER", "MDF_CANH",
                cover_x, y_in, body_top_z, t, y_stop_curve - y_in, filler_wall_h,
            )
        )
        parts.append(
            _make_extruded_xy(
                f"{mod.id}_ROUNDED_TOP_FILLER_CAP", None, "WARDROBE_UPPER", "TOP_FILLER", "MDF_CANH",
                x0, 0.0, total_h - t, w, d_outer, t, poly_full,
            )
        )

    return parts


# ---------------------------------------------------------------------------
# Dựng Khối Hộc Hở Đầu Hồi Độc Lập (ghép chung ĐÚNG 1 hồi 17mm sâu 600mm với Thùng tủ áo)
# ---------------------------------------------------------------------------

def _compile_open_end_unit(
    mod: ModuleSpec,
    x0: float,
    d_outer: float,
    plinth_h: float,
    lower_z0: float,
    lower_z1: float,
    upper_z1: float,
    total_h: float,
    top_filler_h: float,
    is_full_height: bool,
    side: str,
    upper_mod_id: Optional[str],
    ctx: CompileContext,
) -> List[PartIR]:
    """Khối Hộc hở trái/phải tách độc lập, dùng chung hồi sâu 600mm của Thùng tủ áo (không tốn ván đôi):
    - Chỉ dựng 1 hồi phủ ngoài cùng sâu 600mm (sàn Z=0 lên kịch trần).
    - Hộc đáy dưới cao 400mm dùng TẤM BỊT CHẾT kín khít (không tay nắm, không khe móc, phẳng mặt cánh).
    - Các đợt giữa & đợt ngăn tầng dưới khe móc cánh trên kéo sâu đủ 600mm bằng mặt cánh.
    - Tầng trên kịch trần có khớp nối 3 thanh 60mm + cánh mở lọt lòng khe 2.5mm + khe móc 26mm + phào trần kín.
    """
    t = ctx.board_t
    bt = ctx.back_t
    back_recess = ctx.back_recess
    gap = ctx.door_gap
    fg = ctx.finger_gap
    w = float(mod.width)
    ov = dict(mod.module_overrides or {})
    levels = max(3, min(7, int(ov.get("levels", getattr(ctx.spec.overrides, "wardrobe_end_shelf_levels", 5)) or 5)))
    led_mode = str(getattr(ctx.spec.overrides, "wardrobe_led_mode", "HORIZONTAL") or "HORIZONTAL").strip().upper()
    has_led = led_mode in {"HORIZONTAL", "BOTH"} and w > 120.0

    group = "WARDROBE_LOWER"
    parts: List[PartIR] = []
    body_top_z = upper_z1 if is_full_height else lower_z1
    y_in = back_recess + bt
    carcass_d = d_outer - t - gap
    full_d = d_outer - y_in

    is_left = side.upper() == "LEFT"
    outer_side_x = x0 if is_left else (x0 + w - t)
    inner_x0 = (x0 + t) if is_left else x0
    inner_w = max(40.0, w - t)

    # 1) Hồi phủ ngoài cùng nguyên tấm sâu đủ 600mm, từ sàn Z=0 lên kịch trần
    parts.append(
        _make_box(
            f"{mod.id}_OUTER_SIDE",
            mod.id,
            group,
            "SIDE_LEFT" if is_left else "SIDE_RIGHT",
            "MDF_CANH",
            outer_side_x,
            0.0,
            0.0,
            t,
            d_outer,
            total_h,
        )
    )

    # 2) Hậu 8mm chạy suốt lọt lòng
    parts.append(
        _make_box(
            f"{mod.id}_BACK",
            mod.id,
            group,
            "BACK_PANEL",
            "MDF_HAU",
            inner_x0,
            back_recess,
            lower_z0 + t,
            inner_w,
            bt,
            max(50.0, body_top_z - lower_z0 - 2.0 * t),
        )
    )

    # 3) Len chân trước/sau cao plinth_h (bằng mặt thùng)
    if plinth_h > 0.0:
        parts.append(
            _make_box(
                f"{mod.id}_PLINTH_FRONT", None, group, "PLINTH", "MDF_THUNG",
                inner_x0, carcass_d - t, 0.0, inner_w, t, plinth_h,
            )
        )
        parts.append(
            _make_box(
                f"{mod.id}_PLINTH_BACK", None, group, "PLINTH", "MDF_THUNG",
                inner_x0, 0.0, 0.0, inner_w, t, plinth_h,
            )
        )

    # 4) Đáy thùng dưới sâu đủ 600mm bằng mặt cánh
    parts.append(
        _make_box(
            f"{mod.id}_BOTTOM", mod.id, group, "BOTTOM_PANEL", "MDF_CANH",
            inner_x0, y_in, lower_z0, inner_w, full_d, t,
        )
    )

    # 5) Hộc đáy dưới cao 400mm: Nắp hộc sâu 600mm + TẤM BỊT CHẾT KÍN KHÍT (không tay nắm, không khe móc)
    closed_top_z = min(lower_z1 - 300.0, max(lower_z0 + 180.0, 400.0))
    if closed_top_z > lower_z0 + 2.0 * t + 60.0:
        parts.append(
            _make_box(
                f"{mod.id}_OPEN_BOT_TOP", mod.id, group, "SHELF", "MDF_CANH",
                inner_x0, y_in, closed_top_z - t, inner_w, full_d, t,
            )
        )
        dead_panel_h = (closed_top_z - t) - (lower_z0 + t)
        parts.append(
            _make_box(
                f"{mod.id}_OPEN_BOT_COVER",
                mod.id,
                group,
                "OPEN_SHELF_LOWER_COVER",
                "MDF_CANH",
                inner_x0,
                d_outer - t,
                lower_z0 + t,
                inner_w,
                t,
                dead_panel_h,
            )
        )
        open_z0 = closed_top_z
    else:
        open_z0 = lower_z0 + t

    # 6) Đợt ngăn tầng dưới khe móc cánh trên — SÂU ĐỦ 600mm BẰNG MẶT CÁNH
    parts.append(
        _make_box(
            f"{mod.id}_LOWER_TOP", mod.id, group, "TOP_PANEL", "MDF_CANH",
            inner_x0, y_in, lower_z1 - t, inner_w, full_d, t,
        )
    )

    # 7) Các đợt hở giữa sâu đủ 600mm bằng mặt cánh + LED âm đợt
    open_z1 = lower_z1 - t
    open_levels = max(2, min(6, levels - 1))
    if open_z1 - open_z0 > 240.0:
        step_h = (open_z1 - open_z0) / (open_levels + 1)
        for idx in range(1, open_levels + 1):
            sz = open_z0 + idx * step_h - 0.5 * t
            parts.append(
                _make_box(
                    f"{mod.id}_OPEN_SHELF_{idx}", mod.id, group, "SHELF", "MDF_CANH",
                    inner_x0, y_in, sz, inner_w, full_d, t,
                )
            )
            if has_led and inner_w > 80.0:
                parts.append(
                    _make_box(
                        f"{mod.id}_LED_SHELF_{idx}", mod.id, group, "LED_STRIP_UNDER", "LED_GAM_TU",
                        inner_x0 + 20.0, max(y_in + 20.0, d_outer - 55.0), sz - 7.0, inner_w - 40.0, 18.0, 7.0,
                    )
                )
    if has_led and inner_w > 80.0:
        parts.append(
            _make_box(
                f"{mod.id}_LED_TOP", mod.id, group, "LED_STRIP_UNDER", "LED_GAM_TU",
                inner_x0 + 20.0, max(y_in + 20.0, d_outer - 55.0), open_z1 - 7.0, inner_w - 40.0, 18.0, 7.0,
            )
        )

    # 8) Tầng trên kịch trần: khớp nối 3 thanh 60mm + nóc trên + cánh lọt lòng khe 2.5mm nâng khe móc 26mm + phào trần kín
    if is_full_height and upper_z1 > lower_z1 + t:
        u_mid = upper_mod_id or f"{mod.id}_UPPER"
        u_group = "WARDROBE_UPPER"
        jh = min(60.0, max(20.0, (upper_z1 - lower_z1) - 2.0 * t))
        parts.append(
            _make_box(
                f"{u_mid}_JOINT_BLOCKER_60", u_mid, u_group, "JOINT_BLOCKER_60", "MDF_THUNG",
                inner_x0, carcass_d - t, lower_z1, inner_w, t, jh,
            )
        )
        sup_y = carcass_d - t - 60.0
        if sup_y > y_in + t + 5.0:
            parts.append(
                _make_box(
                    f"{u_mid}_JOINT_SUPPORT_FRONT_60", u_mid, u_group, "JOINT_SUPPORT_60", "MDF_THUNG",
                    inner_x0, sup_y, lower_z1, inner_w, 60.0, t,
                )
            )
        parts.append(
            _make_box(
                f"{u_mid}_JOINT_CLEAT_BACK_60", u_mid, u_group, "WALL_CLEAT", "MDF_THUNG",
                inner_x0, y_in, lower_z1, inner_w, t, jh,
            )
        )
        parts.append(
            _make_box(
                f"{u_mid}_UPPER_TOP", u_mid, u_group, "TOP_PANEL", "MDF_THUNG",
                inner_x0, y_in, upper_z1 - t, inner_w, carcass_d - y_in, t,
            )
        )
        # Cánh mở lọt lòng giữa 2 hồi 600mm (khe 2.5mm 2 bên & đỉnh, khe móc dưới 26mm)
        u_door_w = max(40.0, inner_w - 2.0 * gap)
        u_door_z0 = lower_z1 + fg
        u_door_h = max(60.0, (upper_z1 - gap) - u_door_z0)
        parts.append(
            _make_beveled_door_45(
                part_id=f"{u_mid}_DOOR_1",
                module_id=u_mid,
                group=u_group,
                role="DOOR_BEVELED_45",
                material_group="MDF_CANH",
                x=inner_x0 + gap,
                y=d_outer - t,
                z=u_door_z0,
                w=u_door_w,
                t=t,
                h=u_door_h,
                bevel_edge="BOTTOM",
                opening_symbol=OpeningSymbol(
                    swing_dir="LEFT" if is_left else "RIGHT",
                    hinge_side="LEFT" if is_left else "RIGHT",
                    door_count=1,
                ),
            )
        )
        if top_filler_h > t:
            parts.append(
                _make_box(
                    f"{u_mid}_TOP_FILLER_FRONT", None, u_group, "TOP_FILLER", "MDF_CANH",
                    inner_x0, d_outer - t, upper_z1, inner_w, t, top_filler_h,
                )
            )
            parts.append(
                _make_box(
                    f"{u_mid}_TOP_FILLER_BACK", None, u_group, "TOP_FILLER", "MDF_THUNG",
                    inner_x0, 0.0, upper_z1, inner_w, t, top_filler_h,
                )
            )
            parts.append(
                _make_box(
                    f"{u_mid}_TOP_FILLER_CAP", None, u_group, "TOP_FILLER", "MDF_CANH",
                    inner_x0, t, total_h - t, inner_w, d_outer - 2.0 * t, t,
                )
            )

    return parts


# ---------------------------------------------------------------------------
# Dựng hệ ray & cánh lùa lồng nhau (SLIDING, khấu ray 85mm)
# ---------------------------------------------------------------------------

def _build_sliding_tracks_and_doors(
    main_x0: float,
    main_x1: float,
    carcass_d: float,
    lower_z0: float,
    lower_z1: float,
    n_doors: int,
    board_t: float,
    main_mods: List[ModuleSpec],
) -> List[PartIR]:
    parts: List[PartIR] = []
    inner_x0 = main_x0 + board_t
    inner_x1 = main_x1 - board_t
    span_w = inner_x1 - inner_x0
    if span_w <= 400.0 or lower_z1 - lower_z0 <= 400.0:
        return parts

    track_d = 75.0
    track_h = 20.0
    track_y = carcass_d + 5.0
    parts.append(
        _make_box(
            "WARDROBE_SLIDING_TRACK_BOTTOM", None, "WARDROBE_LOWER", "SLIDING_TRACK", "NHOM_KHUNG",
            inner_x0, track_y, lower_z0, span_w, track_d, track_h,
        )
    )
    parts.append(
        _make_box(
            "WARDROBE_SLIDING_TRACK_TOP", None, "WARDROBE_LOWER", "SLIDING_TRACK", "NHOM_KHUNG",
            inner_x0, track_y, lower_z1 - track_h, span_w, track_d, track_h,
        )
    )

    n = max(2, min(4, int(n_doors)))
    overlap_mm = 20.0
    door_w = (span_w + (n - 1) * overlap_mm) / n
    door_z0 = lower_z0 + track_h + 2.0
    door_h = (lower_z1 - track_h - 2.0) - door_z0
    y_back = carcass_d + 12.0
    y_front = carcass_d + 46.0  # cách rãnh sau 34mm (> 17mm ván) -> 0 va chạm AABB

    for i in range(n):
        dx = inner_x0 + i * (door_w - overlap_mm)
        dy = y_back if (i % 2 == 0) else y_front
        mod_ref = main_mods[min(i, len(main_mods) - 1)] if main_mods else None
        is_glass = mod_ref is not None and str(mod_ref.door_material or "").upper() in {"CANH_KINH", "GLASS"}
        mat_g = "CANH_KINH" if is_glass else "MDF_CANH"
        parts.append(
            _make_box(
                f"WARDROBE_SLIDING_DOOR_{i + 1}",
                mod_ref.id if mod_ref is not None else None,
                "WARDROBE_LOWER",
                "SLIDING_DOOR",
                mat_g,
                dx,
                dy,
                door_z0,
                door_w,
                board_t,
                door_h,
                opening_symbol=OpeningSymbol(swing_dir="SLIDING", hinge_side="NONE", door_count=1),
            )
        )
    return parts


# ---------------------------------------------------------------------------
# Hàm biên dịch chính Hệ Tủ Áo
# ---------------------------------------------------------------------------

def compile_wardrobe(ctx: CompileContext) -> None:
    """Biên dịch toàn bộ hệ Tủ Áo vào ctx."""
    spec = ctx.spec
    params = ctx.params
    base_dir = ctx.base_dir
    board_t = ctx.board_t
    door_gap = ctx.door_gap
    shell_builder = ctx.shell_builder
    populator = ctx.populator
    parts = ctx.parts
    mep_points = ctx.mep_points
    audit_items = ctx.audit_items
    elevation_cells = ctx.elevation_cells
    seg0 = ctx.seg0
    total_w = ctx.total_w
    ceiling_h = ctx.ceiling_h
    base_mods = list(ctx.base_mods)
    upper_mods = list(ctx.upper_mods)

    is_full_height = bool(getattr(spec.overrides, "wardrobe_full_height", True))
    is_sliding = str(getattr(spec.overrides, "door_type", "HINGED") or "HINGED").strip().upper() == "SLIDING"
    lwf = max(0.0, float(getattr(spec.overrides, "left_wall_filler", 0.0) or 0.0))
    rwf = max(0.0, float(getattr(spec.overrides, "right_wall_filler", 0.0) or 0.0))

    plinth_h = (
        float(spec.overrides.plinth_height)
        if spec.overrides.plinth_height is not None
        else 60.0
    )
    top_filler_h = float(params.get("top_filler", 60.0)) if is_full_height else 0.0
    max_run_len = float(params.get("max_run_length_mm", 2400.0))
    if not is_full_height:
        upper_mods = []
    upper_h = float(params.get("upper_cabinet_height", 500.0)) if upper_mods else 0.0
    total_h = float(spec.overrides.total_height or ceiling_h)
    lower_z0 = plinth_h
    lower_z1 = total_h - top_filler_h - upper_h
    upper_z1 = total_h - top_filler_h

    # Tách hẳn 3 khối độc lập: Khối đầu trái (Hộc hở hoặc Bo cong) | Thùng tủ áo chính | Khối đầu phải (Hộc hở hoặc Bo cong)
    # Mỗi ranh giới dùng chung ĐÚNG 1 hồi đơn 17mm sâu 600mm (SIDE_LEFT / SIDE_RIGHT của Thùng tủ áo chính -> không tốn ván đôi)
    left_curved_mod: Optional[ModuleSpec] = None
    right_curved_mod: Optional[ModuleSpec] = None
    left_open_mod: Optional[ModuleSpec] = None
    right_open_mod: Optional[ModuleSpec] = None
    main_base_mods = list(base_mods)
    if main_base_mods:
        r0 = str(main_base_mods[0].role or "").strip().upper()
        if r0 in {"END_CURVED_SHELF", "ROUNDED_END_SHELF"}:
            left_curved_mod = main_base_mods.pop(0)
        elif r0 == "OPEN_SHELF" and len(main_base_mods) >= 2:
            left_open_mod = main_base_mods.pop(0)
    if main_base_mods:
        r_last = str(main_base_mods[-1].role or "").strip().upper()
        if r_last in {"END_CURVED_SHELF", "ROUNDED_END_SHELF"}:
            right_curved_mod = main_base_mods.pop(-1)
        elif r_last == "OPEN_SHELF" and len(main_base_mods) >= 2:
            right_open_mod = main_base_mods.pop(-1)

    end_ids = {m.id for m in (left_curved_mod, right_curved_mod, left_open_mod, right_open_mod) if m is not None}
    upper_by_align = {m.align_to_module_id: m for m in upper_mods if m.align_to_module_id}
    main_upper_mods = [
        m
        for m in upper_mods
        if str(m.role or "").strip().upper() not in {"END_CURVED_SHELF", "ROUNDED_END_SHELF"}
        and m.align_to_module_id not in end_ids
    ]

    d_outer = float(seg0.base_depth)
    if is_sliding and d_outer < 630.0:
        d_outer = 650.0
    # Với hệ cánh lùa, khấu ray 85mm -> carcass_d = d_outer - 85mm
    sliding_track_deduct = 85.0
    tier_depth_base = (d_outer - sliding_track_deduct + door_gap + board_t) if is_sliding else d_outer
    tier_depth_upper = d_outer

    x_cursor = lwf
    if left_curved_mod is not None:
        curved_l_parts = _compile_curved_end_shelf(
            mod=left_curved_mod,
            x0=x_cursor,
            d_outer=d_outer,
            plinth_h=plinth_h,
            lower_z0=lower_z0,
            lower_z1=lower_z1,
            upper_z1=upper_z1,
            total_h=total_h,
            top_filler_h=top_filler_h,
            is_full_height=is_full_height and bool(upper_mods),
            round_right=False,
            ctx=ctx,
        )
        parts.extend(curved_l_parts)
        elevation_cells.append(
            {
                "module_id": left_curved_mod.id,
                "tier": "BASE",
                "role": left_curved_mod.role,
                "x0": round(x_cursor, 2),
                "x1": round(x_cursor + float(left_curved_mod.width), 2),
                "center_x": round(x_cursor + 0.5 * float(left_curved_mod.width), 2),
                "inner_w": round(max(0.0, float(left_curved_mod.width) - board_t), 2),
                "hardware_code": left_curved_mod.hardware_code,
            }
        )
        x_cursor += float(left_curved_mod.width)
    elif left_open_mod is not None:
        u_l = upper_by_align.get(left_open_mod.id)
        open_l_parts = _compile_open_end_unit(
            mod=left_open_mod,
            x0=x_cursor,
            d_outer=d_outer,
            plinth_h=plinth_h,
            lower_z0=lower_z0,
            lower_z1=lower_z1,
            upper_z1=upper_z1,
            total_h=total_h,
            top_filler_h=top_filler_h,
            is_full_height=is_full_height and bool(upper_mods),
            side="LEFT",
            upper_mod_id=u_l.id if u_l is not None else None,
            ctx=ctx,
        )
        parts.extend(open_l_parts)
        elevation_cells.append(
            {
                "module_id": left_open_mod.id,
                "tier": "BASE",
                "role": left_open_mod.role,
                "x0": round(x_cursor, 2),
                "x1": round(x_cursor + float(left_open_mod.width), 2),
                "center_x": round(x_cursor + 0.5 * float(left_open_mod.width), 2),
                "inner_w": round(max(0.0, float(left_open_mod.width) - board_t), 2),
                "hardware_code": left_open_mod.hardware_code,
            }
        )
        x_cursor += float(left_open_mod.width)

    main_x0 = x_cursor
    main_parts: List[PartIR] = []
    base_cells = []
    upper_cells = []

    if main_base_mods:
        base_parts, base_cells = _compile_tier(
            tier_name="BASE",
            group_name="WARDROBE_LOWER",
            modules=main_base_mods,
            depth=tier_depth_base,
            z0=lower_z0,
            z1=lower_z1,
            cabinet_type="wardrobe",
            use_top_rails=False,
            plinth_h=plinth_h,
            plinth_recess=0.0,
            top_filler_h=0.0 if main_upper_mods else top_filler_h,
            counter_height=None,
            shell_builder=shell_builder,
            populator=populator,
            audit_items=audit_items,
            base_dir=base_dir,
            max_run_length_mm=max_run_len,
        )
        main_parts.extend(base_parts)

    if main_upper_mods:
        upper_z0 = lower_z1
        upper_parts, upper_cells = _compile_tier(
            tier_name="UPPER",
            group_name="WARDROBE_UPPER",
            modules=main_upper_mods,
            depth=tier_depth_upper,
            z0=upper_z0,
            z1=upper_z1,
            cabinet_type="wardrobe",
            use_top_rails=False,
            plinth_h=0.0,
            plinth_recess=0.0,
            top_filler_h=top_filler_h,
            counter_height=None,
            shell_builder=shell_builder,
            populator=populator,
            audit_items=audit_items,
            base_dir=base_dir,
            omit_bottom_with_60mm_rails=(not is_sliding),
            max_run_length_mm=max_run_len,
        )
        main_parts.extend(upper_parts)

    # Hồi phủ ngoài cùng nguyên tấm kéo kịch sàn Z=0 lên trần cho dải thùng chính
    if main_parts:
        _apply_flush_outer_end_panels(
            main_parts,
            groups=["WARDROBE_LOWER", "WARDROBE_UPPER"],
            end_sides=["LEFT", "RIGHT"],
            board_t=board_t,
            door_gap=door_gap,
            z_bottom_override=0.0,
            z_top_override=total_h,
        )
        # Nếu là hệ cánh lùa: đảm bảo 2 hồi phủ ngoài cùng sâu đủ d_outer và không còn hồi tầng dưới trùng mép
        if is_sliding:
            max_main_x = max((p.origin.x + p.size.w) for p in main_parts)
            full_side_ids = set()
            for p in main_parts:
                if p.role in {"SIDE_LEFT", "SIDE_RIGHT"} and p.origin.z <= 1.0 and p.size.h >= total_h - 1.0:
                    p.size.d = round(d_outer, 2)
                    full_side_ids.add(id(p))
            main_parts = [
                p
                for p in main_parts
                if not (
                    id(p) not in full_side_ids
                    and (
                        (p.role == "SIDE_LEFT" and p.origin.x <= 1.0)
                        or (p.role == "SIDE_RIGHT" and abs((p.origin.x + p.size.w) - max_main_x) <= 1.0)
                    )
                )
            ]
        # Dịch chuyển dải thùng chính sang x_cursor (sau nẹp tường trái + kệ bo cong trái)
        if abs(x_cursor) > 1e-6:
            for p in main_parts:
                p.origin.x = round(p.origin.x + x_cursor, 2)
        parts.extend(main_parts)

        main_w_sum = sum(float(m.width) for m in main_base_mods)
        main_x1 = main_x0 + main_w_sum

        # Nắp phào trần kín mặt trên theo từng khối phào (hỗ trợ tách khối > 2400mm, 0 va chạm AABB)
        if top_filler_h > board_t:
            front_fillers = [
                p for p in main_parts
                if p.role == "TOP_FILLER" and p.id.endswith("_TOP_FILLER_FRONT")
            ]
            side_fillers = [
                p for p in main_parts
                if p.role == "TOP_FILLER" and ("_TOP_FILLER_SIDE_L" in p.id or "_TOP_FILLER_SIDE_R" in p.id)
            ]
            for f_idx, ff in enumerate(front_fillers, start=1):
                cap_x0 = ff.origin.x
                cap_x1 = ff.origin.x + ff.size.w
                # Thu gọn lọt giữa 2 thanh hông phào nếu run này có SIDE_L / SIDE_R
                for sf in side_fillers:
                    if abs(sf.origin.x - cap_x0) <= 1.0:
                        cap_x0 = sf.origin.x + sf.size.w
                    if abs((sf.origin.x + sf.size.w) - cap_x1) <= 1.0:
                        cap_x1 = sf.origin.x
                cap_w = cap_x1 - cap_x0
                cap_d = ff.origin.y - board_t
                if cap_w >= 20.0 and cap_d >= 20.0:
                    parts.append(
                        _make_box(
                            f"WARDROBE_TOP_FILLER_CAP_{f_idx}",
                            None,
                            ff.group,
                            "TOP_FILLER",
                            "MDF_CANH",
                            cap_x0,
                            board_t,
                            ff.origin.z + ff.size.h - board_t,
                            cap_w,
                            cap_d,
                            board_t,
                        )
                    )

        # Nếu là hệ cánh lùa: dựng cặp ray trượt trên/dưới + các cánh lùa lồng nhau
        if is_sliding:
            carcass_d_slide = d_outer - sliding_track_deduct
            parts.extend(
                _build_sliding_tracks_and_doors(
                    main_x0=main_x0,
                    main_x1=main_x1,
                    carcass_d=carcass_d_slide,
                    lower_z0=lower_z0,
                    lower_z1=lower_z1,
                    n_doors=len(main_base_mods),
                    board_t=board_t,
                    main_mods=main_base_mods,
                )
            )
        x_cursor = main_x1

    if right_curved_mod is not None:
        curved_r_parts = _compile_curved_end_shelf(
            mod=right_curved_mod,
            x0=x_cursor,
            d_outer=d_outer,
            plinth_h=plinth_h,
            lower_z0=lower_z0,
            lower_z1=lower_z1,
            upper_z1=upper_z1,
            total_h=total_h,
            top_filler_h=top_filler_h,
            is_full_height=is_full_height and bool(upper_mods),
            round_right=True,
            ctx=ctx,
        )
        parts.extend(curved_r_parts)
        elevation_cells.append(
            {
                "module_id": right_curved_mod.id,
                "tier": "BASE",
                "role": right_curved_mod.role,
                "x0": round(x_cursor, 2),
                "x1": round(x_cursor + float(right_curved_mod.width), 2),
                "center_x": round(x_cursor + 0.5 * float(right_curved_mod.width), 2),
                "inner_w": round(max(0.0, float(right_curved_mod.width) - board_t), 2),
                "hardware_code": right_curved_mod.hardware_code,
            }
        )
        x_cursor += float(right_curved_mod.width)
    elif right_open_mod is not None:
        u_r = upper_by_align.get(right_open_mod.id)
        open_r_parts = _compile_open_end_unit(
            mod=right_open_mod,
            x0=x_cursor,
            d_outer=d_outer,
            plinth_h=plinth_h,
            lower_z0=lower_z0,
            lower_z1=lower_z1,
            upper_z1=upper_z1,
            total_h=total_h,
            top_filler_h=top_filler_h,
            is_full_height=is_full_height and bool(upper_mods),
            side="RIGHT",
            upper_mod_id=u_r.id if u_r is not None else None,
            ctx=ctx,
        )
        parts.extend(open_r_parts)
        elevation_cells.append(
            {
                "module_id": right_open_mod.id,
                "tier": "BASE",
                "role": right_open_mod.role,
                "x0": round(x_cursor, 2),
                "x1": round(x_cursor + float(right_open_mod.width), 2),
                "center_x": round(x_cursor + 0.5 * float(right_open_mod.width), 2),
                "inner_w": round(max(0.0, float(right_open_mod.width) - board_t), 2),
                "hardware_code": right_open_mod.hardware_code,
            }
        )
        x_cursor += float(right_open_mod.width)

    # Nẹp tường trái / phải (bằng mặt cánh tủ, kéo từ sàn Z=0 lên kịch trần)
    filler_y = max(0.0, d_outer - board_t)
    if lwf > 0.0:
        parts.append(
            _make_box(
                "WARDROBE_WALL_FILLER_LEFT",
                None,
                "WARDROBE_LOWER",
                "WALL_FILLER_LEFT",
                "MDF_CANH",
                0.0,
                filler_y,
                0.0,
                lwf,
                board_t,
                total_h,
            )
        )
    if rwf > 0.0:
        parts.append(
            _make_box(
                "WARDROBE_WALL_FILLER_RIGHT",
                None,
                "WARDROBE_LOWER",
                "WALL_FILLER_RIGHT",
                "MDF_CANH",
                x_cursor,
                filler_y,
                0.0,
                rwf,
                board_t,
                total_h,
            )
        )

    # Điểm chờ nguồn Driver LED 12V trên nóc tủ áo (tích hợp ô 4 Tờ chốt A3)
    led_mode = str(getattr(spec.overrides, "wardrobe_led_mode", "HORIZONTAL") or "HORIZONTAL").strip().upper()
    if led_mode != "NONE":
        mep_points.append(
            MepPoint(
                type="DIEN",
                code="NGUON_LED_TU_AO_12V",
                x=round(total_w * 0.5, 2),
                y=0.0,
                elevation_z=round(total_h - max(top_filler_h * 0.5, 30.0), 2),
                ref_z="FLOOR",
                label="Dây chờ nguồn Driver LED 12V (2x1.5mm², giấu trên nóc tủ áo)",
            )
        )

    for c in base_cells + upper_cells:
        elevation_cells.append(
            {
                "module_id": c.module_id,
                "tier": c.tier,
                "role": c.role,
                "x0": round(c.module_x0 + main_x0, 2),
                "x1": round(c.module_x1 + main_x0, 2),
                "center_x": round(c.center_x + main_x0, 2),
                "inner_w": round(c.inner_w, 2),
                "hardware_code": c.module.hardware_code if c.module else None,
            }
        )
