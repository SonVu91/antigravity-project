"""Bộ biên dịch duy nhất (v5.5.1): CabinetSpec -> CompiledCabinet (PartList IR).

GĐ 1 triển khai hệ Tủ áo (`wardrobe`).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agents.config_loader import resolve_cabinet_params
from agents.design_auditor import audit_wardrobe
from agents.kitchen_compiler import compile_kitchen
from agents.schemas import (
    CabinetSpec,
    CompiledCabinet,
    MepPoint,
    OpeningSymbol,
    PartIR,
    Point3D,
    Size3D,
    Summary2D,
)


def _extract_prefix(moc_cabinet_id: str) -> str:
    if "_" in moc_cabinet_id:
        prefix = moc_cabinet_id.split("_", 1)[0].strip()
        if prefix:
            return prefix
    return moc_cabinet_id.strip() or "TA01"


def _build_opening_symbol(door_type: str, door_count: Optional[int], drawer_count: int) -> OpeningSymbol:
    count = door_count or 0
    if door_type == "SLIDING":
        return OpeningSymbol(
            swing_dir="SLIDING",
            hinge_side="NONE",
            door_count=count if count > 0 else 2,
            drawer_count=drawer_count,
        )
    if count == 1:
        return OpeningSymbol(
            swing_dir="LEFT",
            hinge_side="LEFT",
            door_count=1,
            drawer_count=drawer_count,
        )
    if count >= 2:
        return OpeningSymbol(
            swing_dir="DOUBLE",
            hinge_side="BOTH",
            door_count=count,
            drawer_count=drawer_count,
        )
    return OpeningSymbol(
        swing_dir=None,
        hinge_side="NONE",
        door_count=0,
        drawer_count=drawer_count,
    )


def _make_rounded_rect_2d(
    w: float,
    d: float,
    radius: float,
    round_right: bool = True,
    segments: int = 24,
) -> List[Tuple[float, float]]:
    """Tạo đa giác 2D hình chữ nhật (0..w, 0..d) bo cung tròn ở góc trước-ngoài."""
    r = max(1.0, min(float(radius), w * 0.85, d * 0.49))
    seg = max(4, int(segments))
    pts: List[Tuple[float, float]] = [(0.0, 0.0), (w, 0.0)]
    if round_right:
        cx = w - r
        cy = d - r
        for k in range(seg + 1):
            ang = (math.pi / 2.0) * (k / seg)
            pts.append((round(cx + r * math.cos(ang), 3), round(cy + r * math.sin(ang), 3)))
        pts.append((0.0, d))
    else:
        pts.append((w, d))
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
    """Tạo đa giác vỏ bo đặc dày thickness chạy kín mặt trước vòng qua cung tròn bán kính radius."""
    max_r = max(10.0, min(w * 0.85, d * 0.45))
    r = max(10.0, min(float(radius), max_r))
    t_eff = max(2.0, min(float(thickness), max(2.0, r - 4.0)))
    r_in = max(4.0, r - t_eff)
    seg = max(6, int(segments))

    pts_right: List[Tuple[float, float]] = []
    cx = w - r
    cy = d - r
    # Biên ngoài: từ mép hông (w, d - r) vòng cung tròn sang (w - r, d) rồi chạy kín sang (0, d)
    for k in range(seg + 1):
        ang = (math.pi / 2.0) * (k / seg)
        pts_right.append((round(cx + r * math.cos(ang), 3), round(cy + r * math.sin(ang), 3)))
    if cx > 1e-3:
        pts_right.append((0.0, round(d, 3)))
        pts_right.append((0.0, round(d - t_eff, 3)))
    # Biên trong: chạy ngược cung đồng tâm bán kính r_in về (w - t_eff, d - r)
    for k in range(seg, -1, -1):
        ang = (math.pi / 2.0) * (k / seg)
        pts_right.append((round(cx + r_in * math.cos(ang), 3), round(cy + r_in * math.sin(ang), 3)))

    if round_right:
        return pts_right
    # Lật gương theo X cho đầu hồi bên trái (giữ hướng CCW)
    return [(round(w - px, 3), py) for px, py in reversed(pts_right)]


def _make_cutout_mid_front_2d(
    w: float,
    total_h: float,
    lower_h_solid: float,
    upper_h_solid: float,
    radius: float,
    round_right: bool = True,
    segments: int = 20,
) -> List[Tuple[float, float]]:
    """Tạo đa giác 2D trên mặt XZ cho vách bo cong hở ở giữa với 4 cung bo (2 ngoài lồi + 2 trong lõm)."""
    z_bot = max(50.0, min(float(lower_h_solid), total_h * 0.65))
    z_top = min(total_h - 50.0, max(z_bot + 40.0, total_h - float(upper_h_solid)))
    cut_h = z_top - z_bot
    if cut_h <= 20.0 or w <= 40.0:
        return [(0.0, 0.0), (round(w, 3), 0.0), (round(w, 3), round(total_h, 3)), (0.0, round(total_h, 3))]

    cut_w = max(20.0, min(w * 0.65, max(40.0, w - 80.0), w - 20.0))
    r_max_w = cut_w * 0.45
    r_max_h = cut_h * 0.20
    r_arc = max(4.0, min(float(radius) * 0.55, r_max_w, r_max_h))
    r_out = r_arc
    r_in = r_arc
    seg = max(4, int(segments))
    x_in = w - cut_w

    pts_right: List[Tuple[float, float]] = [
        (0.0, 0.0),
        (round(w, 3), 0.0),
    ]
    # Cung 1 (Góc ngoài dưới — bo lồi): tâm (w - r_out, z_bot), góc 0 -> +pi/2, z in [z_bot, z_bot + r_out]
    cx_ob = w - r_out
    cz_ob = z_bot
    for k in range(seg + 1):
        ang = (math.pi / 2.0) * (k / seg)
        pts_right.append((round(cx_ob + r_out * math.cos(ang), 3), round(cz_ob + r_out * math.sin(ang), 3)))

    # Cung 2 (Góc trong dưới — bo lõm): tâm (x_in + r_in, z_bot + r_out + r_in), góc -pi/2 -> -pi
    cx_ib = x_in + r_in
    cz_ib = z_bot + r_out + r_in
    for k in range(seg + 1):
        ang = -(math.pi / 2.0) - (math.pi / 2.0) * (k / seg)
        pts_right.append((round(cx_ib + r_in * math.cos(ang), 3), round(cz_ib + r_in * math.sin(ang), 3)))

    # Cung 3 (Góc trong trên — bo lõm): tâm (x_in + r_in, z_top - r_out - r_in), góc +pi -> +pi/2
    cx_it = x_in + r_in
    cz_it = z_top - r_out - r_in
    for k in range(seg + 1):
        ang = math.pi - (math.pi / 2.0) * (k / seg)
        pts_right.append((round(cx_it + r_in * math.cos(ang), 3), round(cz_it + r_in * math.sin(ang), 3)))

    # Cung 4 (Góc ngoài trên — bo lồi): tâm (w - r_out, z_top), góc -pi/2 -> 0, z in [z_top - r_out, z_top]
    cx_ot = w - r_out
    cz_ot = z_top
    for k in range(seg + 1):
        ang = -(math.pi / 2.0) + (math.pi / 2.0) * (k / seg)
        pts_right.append((round(cx_ot + r_out * math.cos(ang), 3), round(cz_ot + r_out * math.sin(ang), 3)))

    pts_right.extend(
        [
            (round(w, 3), round(total_h, 3)),
            (0.0, round(total_h, 3)),
        ]
    )

    if round_right:
        return pts_right
    return [(round(w - px, 3), pz) for px, pz in reversed(pts_right)]


def _build_wardrobe_detail_parts(
    spec: CabinetSpec,
    resolved: Dict[str, Any],
    prefix: str,
    module_layouts: List[Dict[str, Any]],
    d_outer: float,
    base_z: float,
    plinth_height: float,
    z_lower: float,
    lower_h: float,
    z_upper: float,
    upper_h: float,
    z_top: float,
    top_filler: float,
    default_door_type: str,
) -> List[PartIR]:
    """Sinh đầy đủ kết cấu ván chi tiết 3ds Max (max_only=True, skp_export=False)."""
    t = float(resolved.get("board_thickness", 17.0))
    t_back = float(resolved.get("back_panel_thickness", 9.0))
    back_recess = float(resolved.get("back_panel_recess", 10.0))
    gap = float(resolved.get("door_gap", 2.0))
    spacer_w = float(resolved.get("inner_drawer_hinge_spacer", 60.0))
    drawer_face_h = float(resolved.get("drawer_face_height", 165.0))
    drawer_finger_gap = float(resolved.get("drawer_finger_gap", 25.0))
    upper_door_style = str(resolved.get("upper_door_style", "BEVELED_45")).upper()
    lower_door_style = str(resolved.get("lower_door_style", "HANDLE")).upper()
    FINGER_GAP = 25.0
    STOP_H = 50.0

    def _get_mod_carcass_d(mod_obj: Any) -> float:
        role_u = str(mod_obj.role or "").upper()
        if role_u in ("OPEN_SHELF", "ROUNDED_END_SHELF"):
            return d_outer
        dt_u = str(mod_obj.module_overrides.get("door_type") or default_door_type).upper()
        if dt_u == "SLIDING":
            return max(50.0, d_outer - 70.0)
        return max(50.0, d_outer - t - gap)

    group_thung = f"{prefix}_THUNG"
    group_canh_go = f"{prefix}_CANH_GO"
    group_canh_kinh = f"{prefix}_CANH_KINH"
    group_ngan_keo = f"{prefix}_NGAN_KEO_TRONG"
    group_phu_kien = f"{prefix}_PHU_KIEN"

    detail_parts: List[PartIR] = []

    def _add_part(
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
    ) -> None:
        if w <= 0.0 or d <= 0.0 or h <= 0.0:
            return
        detail_parts.append(
            PartIR(
                id=part_id,
                module_id=module_id,
                group=group,
                role=role,
                material_group=material_group,
                geom_type="BOX",
                origin=Point3D(x=x, y=y, z=z),
                size=Size3D(w=w, d=d, h=h),
                pivot_mode="MIN_CORNER",
                skp_export=False,
                max_only=True,
            )
        )

    for mod_idx, layout in enumerate(module_layouts):
        mod = layout["mod"]
        x0 = float(layout["x0"])
        w = float(mod.width)
        mod_role = str(mod.role or "").upper()
        mod_door_type = str(mod.module_overrides.get("door_type") or default_door_type).upper()
        n_drw = int(mod.inner_drawers or 0)
        n_outer_drw = int(mod.module_overrides.get("outer_drawers") or 0)
        door_material = str(mod.door_material or "WOOD").upper()

        if mod_role == "ROUNDED_END_SHELF":
            round_right = mod_idx == len(module_layouts) - 1
            full_h = lower_h + upper_h
            carcass_d_r = (
                max(50.0, d_outer - 70.0)
                if mod_door_type == "SLIDING"
                else max(50.0, d_outer - t - gap)
            )
            has_rounded_v2 = any(
                k in mod.module_overrides
                for k in (
                    "rounded_radius",
                    "rounded_style",
                    "rounded_lower_height",
                    "rounded_lower_mode",
                )
            )
            if has_rounded_v2:
                max_r_allowed = max(30.0, min(w * 0.85, d_outer * 0.45))
                default_r = min(120.0, w * 0.45, d_outer * 0.35)
                raw_r = mod.module_overrides.get("rounded_radius")
                radius = max(30.0, min(float(raw_r if raw_r is not None else default_r), max_r_allowed))
                rounded_style = str(mod.module_overrides.get("rounded_style") or "SOLID_FULL").strip().upper()
                if rounded_style not in ("SOLID_FULL", "CUTOUT_MID"):
                    rounded_style = "SOLID_FULL"
                raw_lh = mod.module_overrides.get("rounded_lower_height")
                max_lh = max(400.0, lower_h - 350.0)
                closed_bot_h = max(400.0, min(float(raw_lh if raw_lh is not None else 850.0), max_lh))
                rounded_lower_mode = str(
                    mod.module_overrides.get("rounded_lower_mode") or "HINGED_BEVELED"
                ).strip().upper()
                if rounded_lower_mode not in ("HINGED_BEVELED", "DRAWERS_3"):
                    rounded_lower_mode = "HINGED_BEVELED"
            else:
                radius = min(80.0, w * 0.45, d_outer * 0.35)
                rounded_style = "LEGACY"
                closed_bot_h = min(500.0, max(200.0, lower_h * 0.25))
                rounded_lower_mode = "LEGACY"

            outer_2d = _make_rounded_rect_2d(
                w, d_outer, radius, round_right=round_right, segments=24 if has_rounded_v2 else 8
            )
            outer_2d_plinth = _make_rounded_rect_2d(
                w, carcass_d_r, radius, round_right=round_right, segments=24 if has_rounded_v2 else 8
            )
            y_in_r = back_recess + t_back

            def _add_rounded_poly(
                part_id: str,
                role_name: str,
                z_pos: float,
                thickness_val: float = t,
                poly_2d: Optional[List[Tuple[float, float]]] = None,
                depth_val: float = d_outer,
                mod_id_val: Optional[str] = mod.id,
                mat_group: str = "MDF_THUNG",
                extrude_plane: str = "XY",
                y_pos: float = 0.0,
                height_val: Optional[float] = None,
                x_pos: float = x0,
                width_val: float = w,
            ) -> None:
                if thickness_val <= 0.0:
                    return
                h_box = height_val if height_val is not None else thickness_val
                detail_parts.append(
                    PartIR(
                        id=part_id,
                        module_id=mod_id_val,
                        group=group_thung,
                        role=role_name,
                        material_group=mat_group,
                        geom_type="EXTRUDED_POLY",
                        origin=Point3D(x=x_pos, y=y_pos, z=z_pos),
                        size=Size3D(w=width_val, d=depth_val, h=h_box),
                        pivot_mode="MIN_CORNER",
                        extrude_plane=extrude_plane,
                        outer_2d=poly_2d if poly_2d is not None else outer_2d,
                        thickness=thickness_val,
                        skp_export=False,
                        max_only=True,
                    )
                )

            if has_rounded_v2:
                total_body_h = plinth_height + full_h
                has_left_side_r = round_right and (mod_idx == 0)
                if round_right:
                    x_shelf_0 = (x0 + t) if has_left_side_r else x0
                    w_shelf = max(20.0, w - (t if has_left_side_r else 0.0))
                    cover_x = x0 + w - t
                    clamp_x = (x0 + t) if has_left_side_r else x0
                else:
                    x_shelf_0 = x0
                    w_shelf = max(20.0, w - t)
                    cover_x = x0
                    clamp_x = x0 + w - 2.0 * t
                back_x = x_shelf_0

                # Tấm hồi chính sát tủ lao thẳng xuống đất (z = base_z); nếu round_right & mod_idx > 0 dùng chung hồi phải của khoang idx-1
                if round_right:
                    if has_left_side_r:
                        _add_part(
                            f"P_{mod.id}_SIDE_L",
                            mod.id,
                            group_thung,
                            "SIDE_LEFT",
                            "MDF_THUNG",
                            x0,
                            0.0,
                            base_z,
                            t,
                            d_outer,
                            total_body_h,
                        )
                else:
                    _add_part(
                        f"P_{mod.id}_SIDE_R",
                        mod.id,
                        group_thung,
                        "SIDE_RIGHT",
                        "MDF_THUNG",
                        x0 + w - t,
                        0.0,
                        base_z,
                        t,
                        d_outer,
                        total_body_h,
                    )

                # Thanh kẹp đôi sâu 70mm sát mặt trong hồi chính/vách ngăn chung, lao từ sàn lên kịch trần
                clamp_d = min(70.0, max(20.0, d_outer - t - y_in_r))
                clamp_y = max(y_in_r, d_outer - t - clamp_d)
                _add_part(
                    f"P_{mod.id}_ROUNDED_SIDE_CLAMP",
                    mod.id,
                    group_thung,
                    "ROUNDED_SIDE_CLAMP",
                    "MDF_THUNG",
                    clamp_x,
                    clamp_y,
                    base_z,
                    t,
                    clamp_d,
                    total_body_h + top_filler,
                )

                back_w = max(10.0, w_shelf)
                back_h = full_h - 2.0 * t
                if back_h > 0.0:
                    _add_part(
                        f"P_{mod.id}_BACK",
                        mod.id,
                        group_thung,
                        "BACK_PANEL",
                        "MDF_THUNG",
                        back_x,
                        back_recess,
                        z_lower + t,
                        back_w,
                        t_back,
                        back_h,
                    )

                x_stop = (
                    max(x_shelf_0, cover_x - FINGER_GAP - t)
                    if round_right
                    else min(x_shelf_0 + w_shelf - t, cover_x + t + FINGER_GAP)
                )
                mid_start_z = z_lower + closed_bot_h
                mid_end_z = z_upper if upper_h > 0.0 else (z_lower + lower_h - t)
                mid_span = mid_end_z - mid_start_z

                if rounded_style == "SOLID_FULL":
                    # Kiểu A: SOLID_FULL — Vỏ bo cong đặc lao xuống đất + tấm kẹp hông đứng chắn sau cung bo + đợt & chân là BOX vuông
                    y_stop_curve = max(y_in_r + 40.0, d_outer - radius - t)
                    _add_part(
                        f"P_{mod.id}_ROUNDED_CURVE_BACKING",
                        mod.id,
                        group_thung,
                        "ROUNDED_CURVE_BACKING",
                        "MDF_THUNG",
                        x_shelf_0,
                        max(y_in_r, d_outer - radius - t),
                        base_z,
                        w_shelf,
                        t,
                        total_body_h,
                    )
                    if plinth_height > 0.0:
                        plinth_d_r = max(40.0, y_stop_curve)
                        _add_part(
                            f"P_{mod.id}_ROUNDED_PLINTH",
                            None,
                            group_thung,
                            "PLINTH",
                            "MDF_THUNG",
                            x_shelf_0,
                            max(0.0, plinth_d_r - t),
                            base_z,
                            w_shelf,
                            t,
                            plinth_height,
                        )
                        _add_part(
                            f"P_{mod.id}_ROUNDED_PLINTH_BACK",
                            None,
                            group_thung,
                            "PLINTH",
                            "MDF_THUNG",
                            x_shelf_0,
                            0.0,
                            base_z,
                            w_shelf,
                            t,
                            plinth_height,
                        )
                        if plinth_d_r > 2.0 * t + 10.0:
                            x_plinth_side = (x_shelf_0 + w_shelf - t) if round_right else x_shelf_0
                            _add_part(
                                f"P_{mod.id}_ROUNDED_PLINTH_SIDE",
                                None,
                                group_thung,
                                "PLINTH",
                                "MDF_THUNG",
                                x_plinth_side,
                                t,
                                base_z,
                                t,
                                plinth_d_r - 2.0 * t,
                                plinth_height,
                            )
                    if top_filler > 0.0:
                        top_filler_shell = _make_curved_l_shell_2d(
                            w,
                            d_outer,
                            radius,
                            t,
                            round_right=round_right,
                            segments=24,
                        )
                        _add_rounded_poly(
                            f"P_{mod.id}_ROUNDED_TOP_FILLER",
                            "TOP_FILLER",
                            z_top,
                            thickness_val=top_filler,
                            poly_2d=top_filler_shell,
                            depth_val=d_outer,
                            mod_id_val=None,
                            mat_group="MDF_CANH",
                        )
                        _add_part(
                            f"P_{mod.id}_ROUNDED_TOP_FILLER_BACK",
                            None,
                            group_thung,
                            "TOP_FILLER",
                            "MDF_THUNG",
                            x_shelf_0,
                            0.0,
                            z_top,
                            w_shelf,
                            t,
                            top_filler,
                        )

                    shell_poly = _make_curved_l_shell_2d(
                        w,
                        d_outer,
                        radius,
                        t,
                        round_right=round_right,
                        segments=24,
                    )
                    _add_rounded_poly(
                        f"P_{mod.id}_ROUNDED_FRONT_POST",
                        "ROUNDED_FRONT_POST",
                        base_z,
                        thickness_val=total_body_h,
                        poly_2d=shell_poly,
                        depth_val=d_outer,
                        mod_id_val=mod.id,
                        mat_group="MDF_CANH",
                        extrude_plane="XY",
                        y_pos=0.0,
                        height_val=total_body_h,
                    )

                    d_sq = max(40.0, y_stop_curve - y_in_r)
                    _add_part(f"P_{mod.id}_LOW_BOTTOM", mod.id, group_thung, "BOTTOM_PANEL", "MDF_THUNG", x_shelf_0, y_in_r, z_lower, w_shelf, d_sq, t)
                    _add_part(f"P_{mod.id}_CLOSED_BOT_TOP", mod.id, group_thung, "SHELF", "MDF_THUNG", x_shelf_0, y_in_r, z_lower + closed_bot_h - t, w_shelf, d_sq, t)

                    side_y0 = y_in_r + gap / 2.0
                    side_d = max(40.0, y_stop_curve - y_in_r - gap)
                    z_cap_bot_solid = z_lower + closed_bot_h - t
                    if rounded_lower_mode == "DRAWERS_3":
                        drw_h = max(60.0, (closed_bot_h - 3.0 * FINGER_GAP) / 3.0)
                        for i_drw in range(3):
                            z_drw = z_lower + i_drw * (drw_h + FINGER_GAP)
                            z_top_stop_r = min(z_drw + drw_h + FINGER_GAP, z_cap_bot_solid)
                            _add_part(
                                f"P_{mod.id}_ROUNDED_DRW_{i_drw + 1}",
                                mod.id,
                                group_canh_go,
                                "OUTER_DRAWER_BOX",
                                "MDF_CANH",
                                cover_x,
                                side_y0,
                                z_drw,
                                t,
                                side_d,
                                drw_h,
                            )
                            _add_part(
                                f"P_{mod.id}_ROUNDED_DRW_{i_drw + 1}_STOP",
                                mod.id,
                                group_thung,
                                "DRAWER_FACE_STOP",
                                "MDF_THUNG",
                                x_stop,
                                side_y0,
                                z_top_stop_r - STOP_H,
                                t,
                                side_d,
                                STOP_H,
                            )
                    else:
                        door_h = max(50.0, closed_bot_h - FINGER_GAP - gap)
                        door_z = z_lower + gap / 2.0
                        _add_part(
                            f"P_{mod.id}_ROUNDED_BOT_COVER",
                            mod.id,
                            group_canh_go,
                            "ROUNDED_LOWER_COVER",
                            "MDF_CANH",
                            cover_x,
                            side_y0,
                            door_z,
                            t,
                            side_d,
                            door_h,
                        )
                        _add_part(
                            f"P_{mod.id}_ROUNDED_BOT_STOP",
                            mod.id,
                            group_thung,
                            "DRAWER_FACE_STOP",
                            "MDF_THUNG",
                            x_stop,
                            side_y0,
                            z_cap_bot_solid - STOP_H,
                            t,
                            side_d,
                            STOP_H,
                        )

                    if mid_span > 3.0 * t + 30.0:
                        step_r = mid_span / 4.0
                        for s_idx in range(1, 4):
                            z_sh = mid_start_z + s_idx * step_r - t / 2.0
                            _add_part(f"P_{mod.id}_SHELF_{s_idx}", mod.id, group_thung, "SHELF", "MDF_THUNG", x_shelf_0, y_in_r, z_sh, w_shelf, d_sq, t)

                    if upper_h > 0.0:
                        _add_part(f"P_{mod.id}_UPP_BOTTOM", mod.id, group_thung, "BOTTOM_PANEL", "MDF_THUNG", x_shelf_0, y_in_r, z_upper, w_shelf, d_sq, t)
                        _add_part(f"P_{mod.id}_TOP", mod.id, group_thung, "TOP_PANEL", "MDF_THUNG", x_shelf_0, y_in_r, z_lower + full_h - t, w_shelf, d_sq, t)
                        _add_part(
                            f"P_{mod.id}_ROUNDED_TOP_COVER",
                            mod.id,
                            group_canh_go,
                            "ROUNDED_TOP_COVER",
                            "MDF_CANH",
                            cover_x,
                            side_y0,
                            z_upper + FINGER_GAP,
                            t,
                            side_d,
                            max(40.0, upper_h - FINGER_GAP - gap / 2.0),
                        )
                        _add_part(
                            f"P_{mod.id}_ROUNDED_TOP_STOP",
                            mod.id,
                            group_thung,
                            "DRAWER_FACE_STOP",
                            "MDF_THUNG",
                            x_stop,
                            side_y0,
                            z_upper + t,
                            t,
                            side_d,
                            STOP_H,
                        )
                    else:
                        _add_part(f"P_{mod.id}_TOP", mod.id, group_thung, "TOP_PANEL", "MDF_THUNG", x_shelf_0, y_in_r, z_lower + lower_h - t, w_shelf, d_sq, t)
                else:
                    # Kiểu B: CUTOUT_MID — Đầu trên & đáy dưới VUÔNG 90° (BOX), chỉ bo cong hồi chữ C & 3 đợt giữa
                    if plinth_height > 0.0:
                        plinth_d_cut = max(40.0, d_outer - t)
                        _add_part(
                            f"P_{mod.id}_ROUNDED_PLINTH",
                            None,
                            group_thung,
                            "PLINTH",
                            "MDF_THUNG",
                            x_shelf_0,
                            max(0.0, plinth_d_cut - t),
                            base_z,
                            w_shelf,
                            t,
                            plinth_height,
                        )
                        _add_part(
                            f"P_{mod.id}_ROUNDED_PLINTH_BACK",
                            None,
                            group_thung,
                            "PLINTH",
                            "MDF_THUNG",
                            x_shelf_0,
                            0.0,
                            base_z,
                            w_shelf,
                            t,
                            plinth_height,
                        )
                        if plinth_d_cut > 2.0 * t + 10.0:
                            x_plinth_side = (x_shelf_0 + w_shelf - t) if round_right else x_shelf_0
                            _add_part(
                                f"P_{mod.id}_ROUNDED_PLINTH_SIDE",
                                None,
                                group_thung,
                                "PLINTH",
                                "MDF_THUNG",
                                x_plinth_side,
                                t,
                                base_z,
                                t,
                                max(10.0, plinth_d_cut - 2.0 * t),
                                plinth_height,
                            )
                    if top_filler > 0.0:
                        _add_part(
                            f"P_{mod.id}_ROUNDED_TOP_FILLER",
                            None,
                            group_thung,
                            "TOP_FILLER",
                            "MDF_CANH",
                            x0,
                            max(0.0, d_outer - t),
                            z_top,
                            w,
                            t,
                            top_filler,
                        )
                        _add_part(
                            f"P_{mod.id}_ROUNDED_TOP_FILLER_SIDE",
                            None,
                            group_thung,
                            "TOP_FILLER",
                            "MDF_CANH",
                            (x0 + w - t) if round_right else x0,
                            0.0,
                            z_top,
                            t,
                            max(10.0, d_outer - t),
                            top_filler,
                        )
                        _add_part(
                            f"P_{mod.id}_ROUNDED_TOP_FILLER_BACK",
                            None,
                            group_thung,
                            "TOP_FILLER",
                            "MDF_THUNG",
                            x0 if round_right else (x0 + t),
                            0.0,
                            z_top,
                            max(10.0, w - t),
                            t,
                            top_filler,
                        )

                    d_sq_cut = max(40.0, d_outer - t - y_in_r)
                    _add_part(f"P_{mod.id}_LOW_BOTTOM", mod.id, group_thung, "BOTTOM_PANEL", "MDF_THUNG", x_shelf_0, y_in_r, z_lower, w_shelf, d_sq_cut, t)
                    _add_part(f"P_{mod.id}_CLOSED_BOT_TOP", mod.id, group_thung, "SHELF", "MDF_THUNG", x_shelf_0, y_in_r, z_lower + closed_bot_h - t, w_shelf, d_sq_cut, t)

                    side_y0 = y_in_r + gap / 2.0
                    side_d = max(40.0, d_outer - t - y_in_r - gap)
                    z_cap_bot_cut = z_lower + closed_bot_h - t
                    if rounded_lower_mode == "DRAWERS_3":
                        drw_h = max(60.0, (closed_bot_h - 3.0 * FINGER_GAP) / 3.0)
                        for i_drw in range(3):
                            z_drw = z_lower + i_drw * (drw_h + FINGER_GAP)
                            z_top_stop_r = min(z_drw + drw_h + FINGER_GAP, z_cap_bot_cut)
                            _add_part(
                                f"P_{mod.id}_ROUNDED_DRW_{i_drw + 1}",
                                mod.id,
                                group_canh_go,
                                "OUTER_DRAWER_BOX",
                                "MDF_CANH",
                                cover_x,
                                side_y0,
                                z_drw,
                                t,
                                side_d,
                                drw_h,
                            )
                            _add_part(
                                f"P_{mod.id}_ROUNDED_DRW_{i_drw + 1}_STOP",
                                mod.id,
                                group_thung,
                                "DRAWER_FACE_STOP",
                                "MDF_THUNG",
                                x_stop,
                                side_y0,
                                z_top_stop_r - STOP_H,
                                t,
                                side_d,
                                STOP_H,
                            )
                    else:
                        door_h = max(50.0, closed_bot_h - FINGER_GAP - gap)
                        door_z = z_lower + gap / 2.0
                        _add_part(
                            f"P_{mod.id}_ROUNDED_BOT_COVER",
                            mod.id,
                            group_canh_go,
                            "ROUNDED_LOWER_COVER",
                            "MDF_CANH",
                            cover_x,
                            side_y0,
                            door_z,
                            t,
                            side_d,
                            door_h,
                        )
                        _add_part(
                            f"P_{mod.id}_ROUNDED_BOT_STOP",
                            mod.id,
                            group_thung,
                            "DRAWER_FACE_STOP",
                            "MDF_THUNG",
                            x_stop,
                            side_y0,
                            z_cap_bot_cut - STOP_H,
                            t,
                            side_d,
                            STOP_H,
                        )

                    # 3 đợt ngang khoang hở giữa bo cong nhẹ nằm gọn sau vách mặt trước
                    if mid_span > 3.0 * t + 30.0:
                        d_mid_shelf = d_sq_cut
                        r_shelf = min(radius, w_shelf * 0.8, d_mid_shelf * 0.45)
                        shelf_poly = _make_rounded_rect_2d(
                            w_shelf,
                            d_mid_shelf,
                            r_shelf,
                            round_right=round_right,
                            segments=20,
                        )
                        step_r = mid_span / 4.0
                        for s_idx in range(1, 4):
                            z_sh = mid_start_z + s_idx * step_r - t / 2.0
                            _add_rounded_poly(
                                f"P_{mod.id}_SHELF_{s_idx}",
                                "SHELF",
                                z_sh,
                                thickness_val=t,
                                poly_2d=shelf_poly,
                                depth_val=d_mid_shelf,
                                mod_id_val=mod.id,
                                mat_group="MDF_THUNG",
                                extrude_plane="XY",
                                y_pos=y_in_r,
                                height_val=t,
                                x_pos=x_shelf_0,
                                width_val=w_shelf,
                            )

                    # Hồi trước khoét chữ C lao thẳng xuống đất
                    lower_h_solid = plinth_height + closed_bot_h
                    upper_h_solid = upper_h if upper_h > 0.0 else min(300.0, max(120.0, full_h * 0.12))
                    cutout_poly = _make_cutout_mid_front_2d(
                        w,
                        total_body_h,
                        lower_h_solid,
                        upper_h_solid,
                        radius,
                        round_right=round_right,
                        segments=20,
                    )
                    _add_rounded_poly(
                        f"P_{mod.id}_ROUNDED_FRONT_POST",
                        "ROUNDED_FRONT_POST",
                        base_z,
                        thickness_val=t,
                        poly_2d=cutout_poly,
                        depth_val=t,
                        mod_id_val=mod.id,
                        mat_group="MDF_CANH",
                        extrude_plane="XZ",
                        y_pos=d_outer - t,
                        height_val=total_body_h,
                    )

                    if upper_h > 0.0:
                        _add_part(f"P_{mod.id}_UPP_BOTTOM", mod.id, group_thung, "BOTTOM_PANEL", "MDF_THUNG", x_shelf_0, y_in_r, z_upper, w_shelf, d_sq_cut, t)
                        _add_part(f"P_{mod.id}_TOP", mod.id, group_thung, "TOP_PANEL", "MDF_THUNG", x_shelf_0, y_in_r, z_lower + full_h - t, w_shelf, d_sq_cut, t)
                        _add_part(
                            f"P_{mod.id}_ROUNDED_TOP_COVER",
                            mod.id,
                            group_canh_go,
                            "ROUNDED_TOP_COVER",
                            "MDF_CANH",
                            cover_x,
                            side_y0,
                            z_upper + FINGER_GAP,
                            t,
                            side_d,
                            max(40.0, upper_h - FINGER_GAP - gap / 2.0),
                        )
                        _add_part(
                            f"P_{mod.id}_ROUNDED_TOP_STOP",
                            mod.id,
                            group_thung,
                            "DRAWER_FACE_STOP",
                            "MDF_THUNG",
                            x_stop,
                            side_y0,
                            z_upper + t,
                            t,
                            side_d,
                            STOP_H,
                        )
                    else:
                        _add_part(f"P_{mod.id}_TOP", mod.id, group_thung, "TOP_PANEL", "MDF_THUNG", x_shelf_0, y_in_r, z_lower + lower_h - t, w_shelf, d_sq_cut, t)
            else:
                # Nhánh LEGACY (giữ nguyên tương thích test cũ)
                if plinth_height > 0.0:
                    plinth_shell_legacy = _make_curved_l_shell_2d(
                        w,
                        carcass_d_r,
                        min(radius, w, carcass_d_r),
                        t,
                        round_right=round_right,
                        segments=24,
                    )
                    _add_rounded_poly(
                        f"P_{mod.id}_ROUNDED_PLINTH",
                        "PLINTH",
                        base_z,
                        thickness_val=plinth_height,
                        poly_2d=plinth_shell_legacy,
                        depth_val=carcass_d_r,
                        mod_id_val=None,
                        mat_group="MDF_THUNG",
                    )
                if top_filler > 0.0:
                    top_filler_shell_legacy = _make_curved_l_shell_2d(
                        w,
                        d_outer,
                        radius,
                        t,
                        round_right=round_right,
                        segments=24,
                    )
                    _add_rounded_poly(
                        f"P_{mod.id}_ROUNDED_TOP_FILLER",
                        "TOP_FILLER",
                        z_top,
                        thickness_val=top_filler,
                        poly_2d=top_filler_shell_legacy,
                        depth_val=d_outer,
                        mod_id_val=None,
                        mat_group="MDF_CANH",
                    )

                has_left_side_leg = round_right and (mod_idx == 0)
                if round_right:
                    if has_left_side_leg:
                        _add_part(f"P_{mod.id}_SIDE_L", mod.id, group_thung, "SIDE_LEFT", "MDF_THUNG", x0, 0.0, z_lower, t, d_outer, full_h)
                    back_x = (x0 + t) if has_left_side_leg else x0
                    back_w = max(10.0, w - (t if has_left_side_leg else 0.0))
                    cover_x = x0 + w - t
                    post_w = min(w, max(t, radius))
                    post_x = x0 + w - post_w
                else:
                    _add_part(f"P_{mod.id}_SIDE_R", mod.id, group_thung, "SIDE_RIGHT", "MDF_THUNG", x0 + w - t, 0.0, base_z, t, d_outer, plinth_height + full_h)
                    back_x = x0
                    back_w = max(10.0, w - t)
                    cover_x = x0
                    post_w = min(w, max(t, radius))
                    post_x = x0

                back_h = full_h - 2.0 * t
                if back_h > 0.0:
                    _add_part(f"P_{mod.id}_BACK", mod.id, group_thung, "BACK_PANEL", "MDF_THUNG", back_x, back_recess, z_lower + t, back_w, t_back, back_h)

                _add_rounded_poly(f"P_{mod.id}_LOW_BOTTOM", "BOTTOM_PANEL", z_lower)
                _add_rounded_poly(f"P_{mod.id}_CLOSED_BOT_TOP", "SHELF", z_lower + closed_bot_h - t)

                cover_d = max(10.0, d_outer - y_in_r - radius)
                _add_part(
                    f"P_{mod.id}_ROUNDED_BOT_COVER",
                    mod.id,
                    group_canh_go,
                    "ROUNDED_LOWER_COVER",
                    "MDF_CANH",
                    cover_x,
                    y_in_r,
                    z_lower,
                    t,
                    cover_d,
                    closed_bot_h,
                )

                # Phân khu 2: Tầng giữa hở trang trí (3 đợt ngang bo cong + trụ bo mặt trước)
                mid_start_z = z_lower + closed_bot_h
                mid_end_z = z_upper if upper_h > 0.0 else (z_lower + lower_h - t)
                mid_span = mid_end_z - mid_start_z
                if mid_span > 3.0 * t + 30.0:
                    step_r = mid_span / 4.0
                    for s_idx in range(1, 4):
                        z_sh = mid_start_z + s_idx * step_r - t / 2.0
                        _add_rounded_poly(f"P_{mod.id}_SHELF_{s_idx}", "SHELF", z_sh)

                _add_part(
                    f"P_{mod.id}_ROUNDED_FRONT_POST",
                    mod.id,
                    group_thung,
                    "ROUNDED_FRONT_POST",
                    "MDF_THUNG",
                    post_x,
                    d_outer - t,
                    z_lower,
                    post_w,
                    t,
                    full_h,
                )

                # Phân khu 3: Tầng đỉnh trên cùng (hộc kín đồng bộ khối trên)
                if upper_h > 0.0:
                    _add_rounded_poly(f"P_{mod.id}_UPP_BOTTOM", "BOTTOM_PANEL", z_upper)
                    _add_rounded_poly(f"P_{mod.id}_TOP", "TOP_PANEL", z_lower + full_h - t)
                    _add_part(
                        f"P_{mod.id}_ROUNDED_TOP_COVER",
                        mod.id,
                        group_canh_go,
                        "ROUNDED_TOP_COVER",
                        "MDF_CANH",
                        cover_x,
                        y_in_r,
                        z_upper,
                        t,
                        cover_d,
                        upper_h,
                    )
                else:
                    _add_rounded_poly(f"P_{mod.id}_TOP", "TOP_PANEL", z_lower + lower_h - t)
            continue

        if mod_door_type == "SLIDING":
            carcass_d = max(50.0, d_outer - 70.0)
        else:
            carcass_d = max(50.0, d_outer - t - gap)

        has_left_side = mod_idx == 0
        has_right_side = True
        mod_carcass_d = _get_mod_carcass_d(mod)
        next_carcass_d = (
            _get_mod_carcass_d(module_layouts[mod_idx + 1]["mod"])
            if (mod_idx + 1 < len(module_layouts))
            else mod_carcass_d
        )
        shared_d = max(mod_carcass_d, next_carcass_d)
        x_in = (x0 + t) if has_left_side else x0
        w_in = w - (2.0 * t if has_left_side else t)
        y_in = back_recess + t_back
        mod_d_in = max(50.0, mod_carcass_d - y_in)
        use_upper_beveled_gap = (
            upper_h > 0.0
            and upper_door_style == "BEVELED_45"
            and mod_door_type != "SLIDING"
            and upper_h > FINGER_GAP + 2.0 * t + 40.0
        )
        upper_finger_gap = FINGER_GAP if use_upper_beveled_gap else 0.0

        # 1. Thùng rỗng khoang dưới & khoang kịch trần (dùng chung vách ngăn giữa các khoang kề nhau)
        tiers: List[tuple[str, float, float]] = [("LOW", z_lower, lower_h)]
        if upper_h > 0.0:
            tiers.append(("UPP", z_upper, upper_h))

        for tier_tag, z0, h0 in tiers:
            side_z = base_z if tier_tag == "LOW" else z0
            side_h = (plinth_height + lower_h) if tier_tag == "LOW" else h0
            if has_left_side:
                _add_part(f"P_{mod.id}_{tier_tag}_SIDE_L", mod.id, group_thung, "SIDE_LEFT", "MDF_THUNG", x0, 0.0, side_z, t, mod_carcass_d, side_h)
            if has_right_side:
                _add_part(f"P_{mod.id}_{tier_tag}_SIDE_R", mod.id, group_thung, "SIDE_RIGHT", "MDF_THUNG", x0 + w - t, 0.0, side_z, t, shared_d, side_h)
            if w_in > 0.0:
                if tier_tag == "UPP" and use_upper_beveled_gap:
                    _add_part(
                        f"P_{mod.id}_UPP_BOTTOM",
                        mod.id,
                        group_thung,
                        "BOTTOM_PANEL",
                        "MDF_THUNG",
                        x_in,
                        0.0,
                        z0 + upper_finger_gap,
                        w_in,
                        max(40.0, mod_carcass_d - t),
                        t,
                    )
                    _add_part(
                        f"P_{mod.id}_UPP_TOP",
                        mod.id,
                        group_thung,
                        "TOP_PANEL",
                        "MDF_THUNG",
                        x_in,
                        0.0,
                        z0 + h0 - t,
                        w_in,
                        mod_carcass_d,
                        t,
                    )
                    back_h = h0 - upper_finger_gap - 2.0 * t
                    if back_h > 0.0:
                        _add_part(
                            f"P_{mod.id}_UPP_BACK",
                            mod.id,
                            group_thung,
                            "BACK_PANEL",
                            "MDF_THUNG",
                            x_in,
                            back_recess,
                            z0 + upper_finger_gap + t,
                            w_in,
                            t_back,
                            back_h,
                        )
                    _add_part(
                        f"P_{mod.id}_UPP_FINGER_BACKING",
                        mod.id,
                        group_thung,
                        "UPPER_FINGER_BACKING",
                        "MDF_CANH",
                        x_in,
                        mod_carcass_d - t,
                        z0 - (STOP_H - FINGER_GAP) / 2.0,
                        w_in,
                        t,
                        STOP_H,
                    )
                else:
                    top_panel_d = (
                        max(40.0, mod_carcass_d - t)
                        if (tier_tag == "LOW" and use_upper_beveled_gap)
                        else mod_carcass_d
                    )
                    _add_part(f"P_{mod.id}_{tier_tag}_BOTTOM", mod.id, group_thung, "BOTTOM_PANEL", "MDF_THUNG", x_in, 0.0, z0, w_in, mod_carcass_d, t)
                    _add_part(f"P_{mod.id}_{tier_tag}_TOP", mod.id, group_thung, "TOP_PANEL", "MDF_THUNG", x_in, 0.0, z0 + h0 - t, w_in, top_panel_d, t)
                    back_h = h0 - 2.0 * t
                    if back_h > 0.0:
                        _add_part(f"P_{mod.id}_{tier_tag}_BACK", mod.id, group_thung, "BACK_PANEL", "MDF_THUNG", x_in, back_recess, z0 + t, w_in, t_back, back_h)

        # 2. Nội thất bên trong khoang dưới
        d_in = max(50.0, carcass_d - y_in - 15.0)
        inner_bottom_z = z_lower + t
        inner_top_z = z_lower + lower_h - t
        drawers_zone_h = 0.0
        outer_drawers_h = 0.0
        step_z = drawer_face_h + drawer_finger_gap

        if n_outer_drw > 0 and w_in > 0.0:
            drw_y = y_in + 10.0
            outer_drw_w = max(10.0, w - gap)
            outer_drw_x = x0 + gap / 2.0
            slide_clr = 13.0
            outer_box_x = x_in + slide_clr
            outer_box_w = w_in - 2.0 * slide_clr
            outer_box_d = max(40.0, d_outer - t - drw_y)
            outer_box_h = max(60.0, drawer_face_h - 25.0)
            bottom_t = 9.0
            placed_outer = 0
            for i in range(n_outer_drw):
                z_odrw = z_lower + gap / 2.0 + i * step_z
                if z_odrw + drawer_face_h <= inner_top_z:
                    _add_part(
                        f"P_{mod.id}_OUTER_DRW_{i + 1}",
                        mod.id,
                        group_canh_go,
                        "OUTER_DRAWER_BOX",
                        "MDF_CANH",
                        outer_drw_x,
                        d_outer - t,
                        z_odrw,
                        outer_drw_w,
                        t,
                        drawer_face_h,
                    )
                    if outer_box_w > 2.0 * t + 20.0:
                        _add_part(
                            f"P_{mod.id}_OUTER_DRW_{i + 1}_SIDE_L",
                            mod.id,
                            group_ngan_keo,
                            "DRAWER_SIDE_L",
                            "MDF_THUNG",
                            outer_box_x,
                            drw_y,
                            z_odrw + 5.0,
                            t,
                            outer_box_d,
                            outer_box_h,
                        )
                        _add_part(
                            f"P_{mod.id}_OUTER_DRW_{i + 1}_SIDE_R",
                            mod.id,
                            group_ngan_keo,
                            "DRAWER_SIDE_R",
                            "MDF_THUNG",
                            outer_box_x + outer_box_w - t,
                            drw_y,
                            z_odrw + 5.0,
                            t,
                            outer_box_d,
                            outer_box_h,
                        )
                        _add_part(
                            f"P_{mod.id}_OUTER_DRW_{i + 1}_BACK",
                            mod.id,
                            group_ngan_keo,
                            "DRAWER_BACK",
                            "MDF_THUNG",
                            outer_box_x + t,
                            drw_y,
                            z_odrw + 5.0,
                            outer_box_w - 2.0 * t,
                            t,
                            outer_box_h,
                        )
                        _add_part(
                            f"P_{mod.id}_OUTER_DRW_{i + 1}_SUBFRONT",
                            mod.id,
                            group_ngan_keo,
                            "DRAWER_SUBFRONT",
                            "MDF_THUNG",
                            outer_box_x + t,
                            drw_y + outer_box_d - t,
                            z_odrw + 5.0,
                            outer_box_w - 2.0 * t,
                            t,
                            outer_box_h,
                        )
                        _add_part(
                            f"P_{mod.id}_OUTER_DRW_{i + 1}_BOTTOM",
                            mod.id,
                            group_ngan_keo,
                            "DRAWER_BOTTOM",
                            "MDF_THUNG",
                            outer_box_x + t,
                            drw_y + t,
                            z_odrw + 15.0,
                            outer_box_w - 2.0 * t,
                            max(10.0, outer_box_d - 2.0 * t),
                            bottom_t,
                        )
                    placed_outer += 1
            if placed_outer > 0:
                outer_drawers_h = placed_outer * step_z
                z_outer_cap = z_lower + outer_drawers_h
                if z_outer_cap + t <= inner_top_z:
                    _add_part(
                        f"P_{mod.id}_OUTER_DRW_TOP_SHELF",
                        mod.id,
                        group_thung,
                        "SHELF",
                        "MDF_THUNG",
                        x_in,
                        y_in,
                        z_outer_cap,
                        w_in,
                        d_in,
                        t,
                    )
                drawers_zone_h = max(drawers_zone_h, outer_drawers_h)

        if n_drw > 0 and w_in > 0.0:
            drw_y = y_in + 10.0
            drw_d = max(50.0, carcass_d - drw_y - 15.0)
            drw_front_y = drw_y + drw_d - t
            use_hinge_spacer = mod_door_type == "HINGED" and w_in > 2.0 * spacer_w + 150.0
            if use_hinge_spacer:
                drw_x = x_in + spacer_w + gap
                drw_w = max(10.0, w_in - 2.0 * spacer_w - 2.0 * gap)
            else:
                drw_x = x_in + gap
                drw_w = max(10.0, w_in - 2.0 * gap)
            slide_clr = 13.0
            box_w = drw_w - 2.0 * slide_clr
            box_d = max(40.0, drw_d - t)
            box_h = max(60.0, drawer_face_h - 25.0)
            bottom_t = 9.0
            z_cap_inner = min(z_lower + t + gap + n_drw * step_z, inner_top_z)
            for i in range(n_drw):
                z_drw = z_lower + t + gap + i * step_z
                if z_drw + drawer_face_h <= inner_top_z:
                    z_top_stop_in = min(z_drw + drawer_face_h + FINGER_GAP, z_cap_inner)
                    _add_part(
                        f"P_{mod.id}_DRW_{i + 1}",
                        mod.id,
                        group_ngan_keo,
                        "INNER_DRAWER_BOX",
                        "MDF_CANH",
                        drw_x,
                        drw_front_y,
                        z_drw,
                        drw_w,
                        t,
                        drawer_face_h,
                    )
                    _add_part(
                        f"P_{mod.id}_DRW_{i + 1}_STOP",
                        mod.id,
                        group_ngan_keo,
                        "DRAWER_FACE_STOP",
                        "MDF_THUNG",
                        drw_x,
                        max(drw_y, drw_front_y - FINGER_GAP - t),
                        z_top_stop_in - STOP_H,
                        drw_w,
                        t,
                        STOP_H,
                    )
                    if box_w > 2.0 * t + 20.0:
                        _add_part(
                            f"P_{mod.id}_DRW_{i + 1}_SIDE_L",
                            mod.id,
                            group_ngan_keo,
                            "DRAWER_SIDE_L",
                            "MDF_THUNG",
                            drw_x + slide_clr,
                            drw_y,
                            z_drw + 5.0,
                            t,
                            box_d,
                            box_h,
                        )
                        _add_part(
                            f"P_{mod.id}_DRW_{i + 1}_SIDE_R",
                            mod.id,
                            group_ngan_keo,
                            "DRAWER_SIDE_R",
                            "MDF_THUNG",
                            drw_x + slide_clr + box_w - t,
                            drw_y,
                            z_drw + 5.0,
                            t,
                            box_d,
                            box_h,
                        )
                        _add_part(
                            f"P_{mod.id}_DRW_{i + 1}_BACK",
                            mod.id,
                            group_ngan_keo,
                            "DRAWER_BACK",
                            "MDF_THUNG",
                            drw_x + slide_clr + t,
                            drw_y,
                            z_drw + 5.0,
                            box_w - 2.0 * t,
                            t,
                            box_h,
                        )
                        _add_part(
                            f"P_{mod.id}_DRW_{i + 1}_SUBFRONT",
                            mod.id,
                            group_ngan_keo,
                            "DRAWER_SUBFRONT",
                            "MDF_THUNG",
                            drw_x + slide_clr + t,
                            drw_y + box_d - t,
                            z_drw + 5.0,
                            box_w - 2.0 * t,
                            t,
                            box_h,
                        )
                        _add_part(
                            f"P_{mod.id}_DRW_{i + 1}_BOTTOM",
                            mod.id,
                            group_ngan_keo,
                            "DRAWER_BOTTOM",
                            "MDF_THUNG",
                            drw_x + slide_clr + t,
                            drw_y + t,
                            z_drw + 15.0,
                            box_w - 2.0 * t,
                            max(10.0, box_d - 2.0 * t),
                            bottom_t,
                        )
            inner_drw_zone_h = gap + n_drw * step_z + t
            if use_hinge_spacer:
                spacer_z = z_lower + t
                spacer_h = inner_drw_zone_h
                spacer_side_d = max(40.0, drw_d - t)
                _add_part(
                    f"P_{mod.id}_DRW_SPACER_L",
                    mod.id,
                    group_ngan_keo,
                    "DRAWER_HINGE_SPACER",
                    "MDF_THUNG",
                    x_in,
                    drw_front_y,
                    spacer_z,
                    spacer_w,
                    t,
                    spacer_h,
                )
                _add_part(
                    f"P_{mod.id}_DRW_SPACER_L_SIDE",
                    mod.id,
                    group_ngan_keo,
                    "DRAWER_HINGE_SPACER",
                    "MDF_THUNG",
                    x_in + spacer_w - t,
                    drw_y,
                    spacer_z,
                    t,
                    spacer_side_d,
                    spacer_h,
                )
                _add_part(
                    f"P_{mod.id}_DRW_SPACER_R",
                    mod.id,
                    group_ngan_keo,
                    "DRAWER_HINGE_SPACER",
                    "MDF_THUNG",
                    x_in + w_in - spacer_w,
                    drw_front_y,
                    spacer_z,
                    spacer_w,
                    t,
                    spacer_h,
                )
                _add_part(
                    f"P_{mod.id}_DRW_SPACER_R_SIDE",
                    mod.id,
                    group_ngan_keo,
                    "DRAWER_HINGE_SPACER",
                    "MDF_THUNG",
                    x_in + w_in - spacer_w,
                    drw_y,
                    spacer_z,
                    t,
                    spacer_side_d,
                    spacer_h,
                )
            drawers_zone_h = max(drawers_zone_h, inner_drw_zone_h)
            z_cap = z_lower + t + gap + n_drw * step_z
            if z_cap + t <= inner_top_z:
                _add_part(
                    f"P_{mod.id}_DRW_TOP_SHELF",
                    mod.id,
                    group_thung,
                    "SHELF",
                    "MDF_THUNG",
                    x_in,
                    y_in,
                    z_cap,
                    w_in,
                    d_in,
                    t,
                )

        avail_bottom_z = inner_bottom_z + drawers_zone_h
        avail_h = inner_top_z - avail_bottom_z

        if mod_role == "OPEN_SHELF" and w_in > 0.0:
            max_closed_top = z_lower + lower_h - 300.0
            closed_top_z = max(z_lower + t, base_z + 400.0)
            if max_closed_top > z_lower + t:
                closed_top_z = min(closed_top_z, max_closed_top)
            cover_h = max(50.0, closed_top_z - z_lower - FINGER_GAP - gap / 2.0)
            if cover_h > 0.0:
                _add_part(
                    f"P_{mod.id}_OPEN_BOT_COVER",
                    mod.id,
                    group_canh_go,
                    "OPEN_SHELF_LOWER_COVER",
                    "MDF_CANH",
                    x_in + gap / 2.0,
                    d_outer - t,
                    z_lower + gap / 2.0,
                    max(10.0, w_in - gap),
                    t,
                    cover_h,
                )
                _add_part(
                    f"P_{mod.id}_OPEN_BOT_STOP",
                    mod.id,
                    group_thung,
                    "DRAWER_FACE_STOP",
                    "MDF_THUNG",
                    x_in,
                    max(y_in, d_outer - t - FINGER_GAP - t),
                    closed_top_z - t - STOP_H,
                    w_in,
                    t,
                    STOP_H,
                )
            _add_part(
                f"P_{mod.id}_OPEN_BOT_SHELF",
                mod.id,
                group_thung,
                "SHELF",
                "MDF_THUNG",
                x_in,
                y_in,
                closed_top_z - t,
                w_in,
                mod_d_in,
                t,
            )
            open_avail_h = inner_top_z - closed_top_z
            if open_avail_h > 3.0 * t + 50.0:
                step = open_avail_h / 4.0
                for idx in range(1, 4):
                    z_sh = closed_top_z + idx * step - t / 2.0
                    _add_part(
                        f"P_{mod.id}_SHELF_{idx}",
                        mod.id,
                        group_thung,
                        "SHELF",
                        "MDF_THUNG",
                        x_in,
                        y_in,
                        z_sh,
                        w_in,
                        mod_d_in,
                        t,
                    )
        elif mod_role == "SHELVES" and w_in > 0.0 and avail_h > 4.0 * t + 50.0:
            step = avail_h / 5.0
            for idx in range(1, 5):
                z_sh = avail_bottom_z + idx * step - t / 2.0
                _add_part(
                    f"P_{mod.id}_SHELF_{idx}",
                    mod.id,
                    group_thung,
                    "SHELF",
                    "MDF_THUNG",
                    x_in,
                    y_in,
                    z_sh,
                    w_in,
                    d_in,
                    t,
                )
        elif mod.role in ("HANGING_LONG", "HANGING_SHORT") and w_in > 0.0:
            z_top_shelf = z_lower + lower_h - t - 350.0
            if z_top_shelf > avail_bottom_z + 50.0:
                _add_part(
                    f"P_{mod.id}_TOP_SHELF",
                    mod.id,
                    group_thung,
                    "SHELF",
                    "MDF_THUNG",
                    x_in,
                    y_in,
                    z_top_shelf,
                    w_in,
                    d_in,
                    t,
                )
                rod_y = y_in + d_in / 2.0 - 12.5
                rod_z_1 = z_top_shelf - 70.0
                if rod_z_1 > avail_bottom_z + 50.0:
                    _add_part(
                        f"P_{mod.id}_ROD_1",
                        mod.id,
                        group_phu_kien,
                        "HANGING_ROD",
                        "INOX_PHU_KIEN",
                        x_in,
                        rod_y,
                        rod_z_1,
                        w_in,
                        25.0,
                        25.0,
                    )
                    clear_under_rod = rod_z_1 - avail_bottom_z
                    if mod.role == "HANGING_SHORT" and (n_drw == 0 or clear_under_rod >= 1000.0):
                        rod_z_2 = avail_bottom_z + clear_under_rod / 2.0 - 12.5
                        _add_part(
                            f"P_{mod.id}_ROD_2",
                            mod.id,
                            group_phu_kien,
                            "HANGING_ROD",
                            "INOX_PHU_KIEN",
                            x_in,
                            rod_y,
                            rod_z_2,
                            w_in,
                            25.0,
                            25.0,
                        )
                        z_mid_shelf = rod_z_2 + 70.0
                        if z_mid_shelf + t < rod_z_1 - 50.0:
                            _add_part(
                                f"P_{mod.id}_MID_SHELF",
                                mod.id,
                                group_thung,
                                "SHELF",
                                "MDF_THUNG",
                                x_in,
                                y_in,
                                z_mid_shelf,
                                w_in,
                                d_in,
                                t,
                            )

        # 3. Cánh tủ rời
        if mod_door_type == "SLIDING":
            w_slide = w / 2.0 + 10.0
            y1 = d_outer - t
            y2 = d_outer - 2.0 * t - 8.0
            for tier_tag, z0, h0 in tiers:
                if mod_role == "OPEN_SHELF" and tier_tag == "LOW":
                    continue
                tier_z0 = z0 + outer_drawers_h if tier_tag == "LOW" and outer_drawers_h > 0.0 else z0
                tier_h0 = h0 - outer_drawers_h if tier_tag == "LOW" and outer_drawers_h > 0.0 else h0
                door_h = tier_h0 - gap
                if door_h <= 0.0:
                    continue
                z_door = tier_z0 + gap / 2.0
                _add_part(f"P_{mod.id}_{tier_tag}_SLIDE_1", mod.id, group_canh_go, "SLIDING_DOOR", "MDF_CANH", x0, y1, z_door, w_slide, t, door_h)
                _add_part(f"P_{mod.id}_{tier_tag}_SLIDE_2", mod.id, group_canh_go, "SLIDING_DOOR", "MDF_CANH", x0 + w - w_slide, y2, z_door, w_slide, t, door_h)
        else:
            default_doors = 2 if w > 550.0 else 1
            n_doors_low = 0 if mod_role == "OPEN_SHELF" else (mod.door_count if mod.door_count is not None else default_doors)
            n_doors_upp = (
                (mod.door_count if (mod.door_count is not None and mod.door_count >= 1) else default_doors)
                if mod_role == "OPEN_SHELF"
                else (mod.door_count if mod.door_count is not None else default_doors)
            )
            y_door = d_outer - t
            for tier_tag, z0, h0 in tiers:
                n_doors = n_doors_low if tier_tag == "LOW" else n_doors_upp
                if n_doors < 1:
                    continue
                is_open_upp_inset = (mod_role == "OPEN_SHELF" and tier_tag == "UPP" and w_in > 0.0)
                if is_open_upp_inset:
                    door_span_x0 = x_in
                    door_w = max(10.0, (w_in - n_doors * gap) / n_doors)
                    y_door_tier = d_outer - t
                else:
                    door_span_x0 = x0
                    door_w = (w - n_doors * gap) / n_doors
                    y_door_tier = y_door
                tier_z0 = z0 + outer_drawers_h if tier_tag == "LOW" and outer_drawers_h > 0.0 else z0
                tier_h0 = h0 - outer_drawers_h if tier_tag == "LOW" and outer_drawers_h > 0.0 else h0
                is_upper_beveled = (tier_tag == "UPP") and (upper_door_style == "BEVELED_45")
                if tier_tag == "UPP" and use_upper_beveled_gap:
                    z_door = z0 + upper_finger_gap
                    door_h = h0 - upper_finger_gap - gap / 2.0
                else:
                    z_door = tier_z0 + gap / 2.0
                    door_h = tier_h0 - gap
                if door_w <= 0.0 or door_h <= 0.0:
                    continue
                is_glass_tier = (tier_tag == "LOW") and (door_material == "GLASS")
                for idx in range(n_doors):
                    x_door = door_span_x0 + gap / 2.0 + idx * (door_w + gap)
                    d_num = idx + 1
                    if is_glass_tier:
                        fw = min(40.0, door_w / 3.0, door_h / 3.0)
                        inner_gw = door_w - 2.0 * fw
                        inner_gh = door_h - 2.0 * fw
                        _add_part(f"P_{mod.id}_{tier_tag}_DOOR_{d_num}_FRM_L", mod.id, group_canh_kinh, "DOOR_GLASS_FRAME", "NHOM_KHUNG", x_door, y_door_tier, z_door, fw, t, door_h)
                        _add_part(f"P_{mod.id}_{tier_tag}_DOOR_{d_num}_FRM_R", mod.id, group_canh_kinh, "DOOR_GLASS_FRAME", "NHOM_KHUNG", x_door + door_w - fw, y_door_tier, z_door, fw, t, door_h)
                        _add_part(f"P_{mod.id}_{tier_tag}_DOOR_{d_num}_FRM_B", mod.id, group_canh_kinh, "DOOR_GLASS_FRAME", "NHOM_KHUNG", x_door + fw, y_door_tier, z_door, inner_gw, t, fw)
                        _add_part(f"P_{mod.id}_{tier_tag}_DOOR_{d_num}_FRM_T", mod.id, group_canh_kinh, "DOOR_GLASS_FRAME", "NHOM_KHUNG", x_door + fw, y_door_tier, z_door + door_h - fw, inner_gw, t, fw)
                        _add_part(
                            f"P_{mod.id}_{tier_tag}_DOOR_{d_num}_GLASS",
                            mod.id,
                            group_canh_kinh,
                            "DOOR_GLASS_PANE",
                            "CANH_KINH",
                            x_door + fw,
                            d_outer - t / 2.0 - 2.5,
                            z_door + fw,
                            inner_gw,
                            5.0,
                            inner_gh,
                        )
                    else:
                        door_role = "DOOR_BEVELED_45" if is_upper_beveled else "DOOR_WOOD"
                        _add_part(f"P_{mod.id}_{tier_tag}_DOOR_{d_num}", mod.id, group_canh_go, door_role, "MDF_CANH", x_door, y_door_tier, z_door, door_w, t, door_h)

                    # Tay nắm dọc chuẩn nội thất cho cánh tủ mở (HINGED)
                    handle_w = 14.0
                    handle_d = 22.0
                    handle_x = (
                        x_door + 35.0
                        if (n_doors > 1 and idx % 2 == 1)
                        else x_door + door_w - 35.0 - handle_w
                    )
                    if tier_tag == "LOW" and mod_door_type == "HINGED" and lower_door_style == "HANDLE" and door_h >= 1000.0:
                        base_z = float(spec.placement.base_z)
                        handle_h = 600.0 if door_h >= 1800.0 else 300.0
                        z_center = max(z_lower + 400.0, base_z + 1000.0)
                        handle_z = z_center - handle_h / 2.0
                        min_hz = z_door + 40.0
                        max_hz = z_door + door_h - handle_h - 40.0
                        if max_hz >= min_hz:
                            handle_z = max(min_hz, min(handle_z, max_hz))
                        else:
                            handle_z = z_door + (door_h - handle_h) / 2.0
                        _add_part(
                            f"P_{mod.id}_LOWER_HANDLE_{d_num}",
                            mod.id,
                            group_phu_kien,
                            "DOOR_HANDLE",
                            "NHOM_KHUNG",
                            handle_x,
                            d_outer,
                            handle_z,
                            handle_w,
                            handle_d,
                            handle_h,
                        )
                    elif tier_tag == "UPP" and upper_h > 0.0 and not is_upper_beveled and upper_door_style == "HANDLE":
                        handle_h = min(160.0, max(60.0, door_h - 80.0))
                        handle_z = z_door + 40.0
                        _add_part(
                            f"P_{mod.id}_UPPER_HANDLE_{d_num}",
                            mod.id,
                            group_phu_kien,
                            "DOOR_HANDLE",
                            "NHOM_KHUNG",
                            handle_x,
                            d_outer,
                            handle_z,
                            handle_w,
                            handle_d,
                            handle_h,
                        )

    return detail_parts


def compile_cabinet(spec: CabinetSpec, base_dir: Optional[Path] = None) -> CompiledCabinet:
    """Biên dịch `CabinetSpec` thành `CompiledCabinet` (PartList IR v5.5.1)."""
    if spec.cabinet_type == "kitchen":
        return compile_kitchen(spec, base_dir=base_dir)
    if spec.cabinet_type != "wardrobe":
        raise NotImplementedError(f"Hiện chỉ hỗ trợ cabinet_type='wardrobe' hoặc 'kitchen', nhận: {spec.cabinet_type}")

    resolved = resolve_cabinet_params(spec, base_dir=base_dir)
    prefix = _extract_prefix(spec.moc_cabinet_id)

    group_thung = f"{prefix}_THUNG"
    group_canh_go = f"{prefix}_CANH_GO"
    group_ngan_keo = f"{prefix}_NGAN_KEO_TRONG"

    seg = spec.placement.segments[0]
    base_z = float(spec.placement.base_z)
    total_height = float(resolved["total_height"])
    plinth_height = float(resolved["plinth_height"])
    top_filler = float(resolved["top_filler"])
    upper_h = float(resolved.get("upper_cabinet_height", 0.0))
    lower_h = total_height - plinth_height - top_filler - upper_h
    if lower_h <= 0.0:
        raise ValueError(
            f"Chiều cao khoang dưới không dương ({lower_h:.1f}mm): "
            f"total={total_height}, plinth={plinth_height}, top_filler={top_filler}, upper={upper_h}."
        )

    board_thickness = float(resolved.get("board_thickness", 17.0))
    d_outer = float(seg.base_depth)
    door_type = str(resolved.get("door_type", "HINGED"))
    exposed_panel_mode = str(resolved.get("exposed_panel_mode", "REPLACE_SIDE"))
    left_exposed = bool(resolved.get("left_exposed", False))
    left_wall_filler = float(resolved.get("left_wall_filler", 0.0))
    right_wall_filler = float(resolved.get("right_wall_filler", 0.0))
    anti_warp_threshold = float(resolved.get("anti_warp_door_height_threshold", 2000.0))

    z_lower = base_z + plinth_height
    z_upper = z_lower + lower_h
    z_top = z_upper + upper_h

    parts: List[PartIR] = []
    module_layouts: List[Dict[str, Any]] = []
    cursor_x = 0.0

    # Vách ốp phủ ngoài trái (nếu ADD_CLAD_PANEL)
    if left_exposed and exposed_panel_mode == "ADD_CLAD_PANEL":
        parts.append(
            PartIR(
                id="P_LEFT_CLAD",
                module_id=None,
                group=group_canh_go,
                role="CLAD_PANEL_LEFT",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=0.0, y=0.0, z=z_lower),
                size=Size3D(w=board_thickness, d=d_outer, h=lower_h + upper_h),
                pivot_mode="MIN_CORNER",
            )
        )
        cursor_x += board_thickness

    # Nẹp tường trái (kịch sàn - kịch đỉnh)
    full_filler_h = plinth_height + lower_h + upper_h + top_filler
    if left_wall_filler > 0.0:
        parts.append(
            PartIR(
                id="P_LEFT_FILLER",
                module_id=None,
                group=group_thung,
                role="WALL_FILLER_LEFT",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=cursor_x, y=0.0, z=base_z),
                size=Size3D(w=left_wall_filler, d=d_outer, h=full_filler_h),
                pivot_mode="MIN_CORNER",
            )
        )
        cursor_x += left_wall_filler

    # Các khoang tủ dọc theo +X
    for mod in spec.modules:
        mod_door_type = str(mod.module_overrides.get("door_type") or door_type)
        inner_drawers = int(mod.inner_drawers or 0)
        module_layouts.append({"mod": mod, "x0": cursor_x})

        parts.append(
            PartIR(
                id=f"P_{mod.id}_LOWER",
                module_id=mod.id,
                group=group_thung,
                role=mod.role,
                material_group="MDF_THUNG",
                geom_type="BOX",
                origin=Point3D(x=cursor_x, y=0.0, z=z_lower),
                size=Size3D(w=float(mod.width), d=d_outer, h=lower_h),
                pivot_mode="MIN_CORNER",
                opening_symbol=_build_opening_symbol(mod_door_type, mod.door_count, inner_drawers),
            )
        )

        if upper_h > 0.0:
            parts.append(
                PartIR(
                    id=f"P_{mod.id}_UPPER",
                    module_id=mod.id,
                    group=group_thung,
                    role="UPPER_CABINET",
                    material_group="MDF_THUNG",
                    geom_type="BOX",
                    origin=Point3D(x=cursor_x, y=0.0, z=z_upper),
                    size=Size3D(w=float(mod.width), d=d_outer, h=upper_h),
                    pivot_mode="MIN_CORNER",
                    opening_symbol=_build_opening_symbol(mod_door_type, mod.door_count, 0),
                )
            )

        if inner_drawers > 0:
            parts.append(
                PartIR(
                    id=f"P_{mod.id}_DRAWERS",
                    module_id=mod.id,
                    group=group_ngan_keo,
                    role="INNER_DRAWERS",
                    material_group="MDF_THUNG",
                    geom_type="BOX",
                    origin=Point3D(
                        x=cursor_x + board_thickness,
                        y=20.0,
                        z=z_lower + board_thickness,
                    ),
                    size=Size3D(
                        w=max(10.0, float(mod.width) - 2.0 * board_thickness),
                        d=max(10.0, d_outer - 80.0),
                        h=max(10.0, min(lower_h - 100.0, inner_drawers * 180.0)),
                    ),
                    pivot_mode="MIN_CORNER",
                )
            )

        cursor_x += float(mod.width)

    # Khoang bù tự động
    remaining = seg.length - (cursor_x + right_wall_filler)
    if remaining > 1.0:
        parts.append(
            PartIR(
                id="P_AUTO_FILLER",
                module_id="AUTO_FILLER",
                group=group_thung,
                role="AUTO_FILLER",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=cursor_x, y=0.0, z=z_lower),
                size=Size3D(w=remaining, d=d_outer, h=lower_h + upper_h),
                pivot_mode="MIN_CORNER",
            )
        )
        cursor_x += remaining

    # Nẹp tường phải (kịch sàn - kịch đỉnh)
    if right_wall_filler > 0.0:
        parts.append(
            PartIR(
                id="P_RIGHT_FILLER",
                module_id=None,
                group=group_thung,
                role="WALL_FILLER_RIGHT",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=cursor_x, y=0.0, z=base_z),
                size=Size3D(w=right_wall_filler, d=d_outer, h=full_filler_h),
                pivot_mode="MIN_CORNER",
            )
        )
        cursor_x += right_wall_filler

    total_w = max(cursor_x, float(seg.length))
    gap_main = float(resolved.get("door_gap", 2.0))
    if str(door_type).upper() == "SLIDING":
        plinth_d = max(50.0, d_outer - 70.0)
    else:
        plinth_d = max(50.0, d_outer - board_thickness - gap_main)

    # Tách khoảng [straight_x0, straight_x1] cho phần tủ thẳng (loại trừ khối bo cong đầu hồi)
    straight_layouts = [
        ly for ly in module_layouts if str(ly["mod"].role or "").upper() != "ROUNDED_END_SHELF"
    ]
    if straight_layouts:
        first_is_rounded = (
            bool(module_layouts)
            and str(module_layouts[0]["mod"].role or "").upper() == "ROUNDED_END_SHELF"
        )
        last_is_rounded = (
            bool(module_layouts)
            and str(module_layouts[-1]["mod"].role or "").upper() == "ROUNDED_END_SHELF"
        )
        straight_x0 = float(straight_layouts[0]["x0"]) if first_is_rounded else left_wall_filler
        straight_x1 = (
            float(straight_layouts[-1]["x0"]) + float(straight_layouts[-1]["mod"].width)
            if last_is_rounded
            else (total_w - right_wall_filler)
        )
        span_x = straight_x0
        span_w = max(0.0, straight_x1 - straight_x0)
    else:
        span_x = left_wall_filler
        span_w = 0.0

    # Chân tủ rỗng ghép ván 17mm lọt lòng theo từng khoang thẳng (không xuyên hồi, tối ưu thanh đỡ đáy)
    if plinth_height > 0.0 and straight_layouts:
        brace_counter = 0
        straight_idx = 0
        for mod_idx, ly in enumerate(module_layouts):
            mod = ly["mod"]
            if str(mod.role or "").upper() == "ROUNDED_END_SHELF":
                continue
            has_left_side_p = mod_idx == 0
            x0_p = float(ly["x0"])
            w_p = float(mod.width)
            plinth_x = (x0_p + board_thickness) if has_left_side_p else x0_p
            plinth_w = max(10.0, w_p - (2.0 * board_thickness if has_left_side_p else board_thickness))
            front_id = "P_PLINTH" if straight_idx == 0 else f"P_{mod.id}_PLINTH"
            back_id = "P_PLINTH_BACK" if straight_idx == 0 else f"P_{mod.id}_PLINTH_BACK"
            parts.append(
                PartIR(
                    id=front_id,
                    module_id=None,
                    group=group_thung,
                    role="PLINTH",
                    material_group="MDF_THUNG",
                    geom_type="BOX",
                    origin=Point3D(x=plinth_x, y=max(0.0, plinth_d - board_thickness), z=base_z),
                    size=Size3D(w=plinth_w, d=board_thickness, h=plinth_height),
                    pivot_mode="MIN_CORNER",
                )
            )
            parts.append(
                PartIR(
                    id=back_id,
                    module_id=None,
                    group=group_thung,
                    role="PLINTH",
                    material_group="MDF_THUNG",
                    geom_type="BOX",
                    origin=Point3D(x=plinth_x, y=0.0, z=base_z),
                    size=Size3D(w=plinth_w, d=board_thickness, h=plinth_height),
                    pivot_mode="MIN_CORNER",
                )
            )
            if plinth_w > 600.0 and plinth_d > 2.0 * board_thickness + 10.0:
                brace_d = plinth_d - 2.0 * board_thickness
                n_inner = max(1, math.ceil(plinth_w / 550.0) - 1)
                for k_brace in range(1, n_inner + 1):
                    brace_counter += 1
                    brace_x = plinth_x + (plinth_w * k_brace / (n_inner + 1)) - board_thickness / 2.0
                    parts.append(
                        PartIR(
                            id=f"P_PLINTH_BRACE_{brace_counter}",
                            module_id=None,
                            group=group_thung,
                            role="PLINTH",
                            material_group="MDF_THUNG",
                            geom_type="BOX",
                            origin=Point3D(x=brace_x, y=board_thickness, z=base_z),
                            size=Size3D(w=board_thickness, d=brace_d, h=plinth_height),
                            pivot_mode="MIN_CORNER",
                        )
                    )
            straight_idx += 1

    # Phào trần rỗng ghép ván 17mm (thanh mặt trước MDF_CANH + thanh đà đỡ hậu MDF_THUNG)
    if top_filler > 0.0 and span_w > 1.0:
        parts.append(
            PartIR(
                id="P_TOP_FILLER",
                module_id=None,
                group=group_thung,
                role="TOP_FILLER",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=span_x, y=max(0.0, d_outer - board_thickness), z=z_top),
                size=Size3D(w=span_w, d=board_thickness, h=top_filler),
                pivot_mode="MIN_CORNER",
            )
        )
        parts.append(
            PartIR(
                id="P_TOP_FILLER_BACK",
                module_id=None,
                group=group_thung,
                role="TOP_FILLER",
                material_group="MDF_THUNG",
                geom_type="BOX",
                origin=Point3D(x=span_x, y=0.0, z=z_top),
                size=Size3D(w=span_w, d=board_thickness, h=top_filler),
                pivot_mode="MIN_CORNER",
            )
        )

    # Điểm MEP nguồn LED tủ áo
    mep_points = [
        MepPoint(
            type="DIEN",
            code=f"E_LED_{prefix}",
            x=float(seg.length) / 2.0,
            y=50.0,
            elevation_z=base_z + min(2400.0, total_height - 150.0),
            ref_z="FLOOR",
            label=f"Nguon LED tu ao {prefix}",
        )
    ]

    # Kiểm toán 3 cấp (chạy trên tập base_parts để tương thích 100% SketchUp & test cũ)
    audit_report, pending_confirmations = audit_wardrobe(spec, resolved, parts)

    # Nối thêm các tấm ván chi tiết 3ds Max (max_only=True, skp_export=False)
    detail_parts = _build_wardrobe_detail_parts(
        spec=spec,
        resolved=resolved,
        prefix=prefix,
        module_layouts=module_layouts,
        d_outer=d_outer,
        base_z=base_z,
        plinth_height=plinth_height,
        z_lower=z_lower,
        lower_h=lower_h,
        z_upper=z_upper,
        upper_h=upper_h,
        z_top=z_top,
        top_filler=top_filler,
        default_door_type=door_type,
    )
    parts.extend(detail_parts)

    # Tính d_inner phục vụ summary_2d
    deduction_key = "sliding_depth_deduction" if door_type == "SLIDING" else "hinged_depth_deduction"
    default_deduction = 85.0 if door_type == "SLIDING" else 38.0
    d_inner = d_outer - float(resolved.get(deduction_key, default_deduction))

    # Tóm tắt 2D
    elevations: List[Dict[str, Any]] = []
    for s in spec.placement.segments:
        seg_mods = [m for m in spec.modules if m.segment_id == s.id]
        mod_summaries = [
            {
                "id": m.id,
                "w_outer": float(m.width),
                "w_inner": round(float(m.width) - 2.0 * board_thickness, 2),
                "door_material": m.door_material,
                "anti_warp_required": lower_h > anti_warp_threshold,
            }
            for m in seg_mods
        ]
        elevations.append(
            {
                "segment_id": s.id,
                "length": float(s.length),
                "w_outer_total": round(cursor_x, 2),
                "modules": mod_summaries,
            }
        )

    summary_2d = Summary2D(
        plan_2d={
            "shape": spec.placement.shape,
            "segments": [s.id for s in spec.placement.segments],
            "door_type": door_type,
            "d_outer": d_outer,
            "d_inner": d_inner,
        },
        elevations=elevations,
    )

    return CompiledCabinet(
        moc_cabinet_id=spec.moc_cabinet_id,
        schema_version=spec.schema_version,
        ceiling_height=spec.ceiling_height,
        drawing_status=spec.drawing_status,
        pending_confirmations=pending_confirmations,
        world_transform=spec.placement.world_transform,
        parts=parts,
        mep_points=mep_points,
        audit_report=audit_report,
        summary_2d=summary_2d,
    )
