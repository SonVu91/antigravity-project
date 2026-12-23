"""Bộ biên dịch duy nhất (v5.5.1): CabinetSpec -> CompiledCabinet (PartList IR).

GĐ 1 triển khai hệ Tủ áo (`wardrobe`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.config_loader import resolve_cabinet_params
from agents.design_auditor import audit_wardrobe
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


def _build_wardrobe_detail_parts(
    spec: CabinetSpec,
    resolved: Dict[str, Any],
    prefix: str,
    module_layouts: List[Dict[str, Any]],
    d_outer: float,
    z_lower: float,
    lower_h: float,
    z_upper: float,
    upper_h: float,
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

    group_thung = f"{prefix}_THUNG"
    group_canh_go = f"{prefix}_CANH_GO"
    group_canh_kinh = f"{prefix}_CANH_KINH"
    group_ngan_keo = f"{prefix}_NGAN_KEO_TRONG"
    group_phu_kien = f"{prefix}_PHU_KIEN"

    detail_parts: List[PartIR] = []

    def _add_part(
        part_id: str,
        module_id: str,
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

    for layout in module_layouts:
        mod = layout["mod"]
        x0 = float(layout["x0"])
        w = float(mod.width)
        mod_door_type = str(mod.module_overrides.get("door_type") or default_door_type).upper()
        n_drw = int(mod.inner_drawers or 0)
        n_outer_drw = int(mod.module_overrides.get("outer_drawers") or 0)
        door_material = str(mod.door_material or "WOOD").upper()

        if mod_door_type == "SLIDING":
            carcass_d = max(50.0, d_outer - 70.0)
        else:
            carcass_d = max(50.0, d_outer - t - gap)

        w_in = w - 2.0 * t
        y_in = back_recess + t_back
        use_upper_beveled_gap = (
            upper_h > 0.0
            and upper_door_style == "BEVELED_45"
            and mod_door_type != "SLIDING"
            and upper_h > 25.0 + 2.0 * t + 40.0
        )
        upper_finger_gap = 25.0 if use_upper_beveled_gap else 0.0

        # 1. Thùng rỗng khoang dưới & khoang kịch trần
        tiers: List[tuple[str, float, float]] = [("LOW", z_lower, lower_h)]
        if upper_h > 0.0:
            tiers.append(("UPP", z_upper, upper_h))

        for tier_tag, z0, h0 in tiers:
            _add_part(f"P_{mod.id}_{tier_tag}_SIDE_L", mod.id, group_thung, "SIDE_LEFT", "MDF_THUNG", x0, 0.0, z0, t, carcass_d, h0)
            _add_part(f"P_{mod.id}_{tier_tag}_SIDE_R", mod.id, group_thung, "SIDE_RIGHT", "MDF_THUNG", x0 + w - t, 0.0, z0, t, carcass_d, h0)
            if w_in > 0.0:
                if tier_tag == "UPP" and use_upper_beveled_gap:
                    _add_part(
                        f"P_{mod.id}_UPP_BOTTOM",
                        mod.id,
                        group_thung,
                        "BOTTOM_PANEL",
                        "MDF_THUNG",
                        x0 + t,
                        0.0,
                        z0 + upper_finger_gap,
                        w_in,
                        carcass_d,
                        t,
                    )
                    _add_part(
                        f"P_{mod.id}_UPP_TOP",
                        mod.id,
                        group_thung,
                        "TOP_PANEL",
                        "MDF_THUNG",
                        x0 + t,
                        0.0,
                        z0 + h0 - t,
                        w_in,
                        carcass_d,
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
                            x0 + t,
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
                        x0 + t,
                        max(y_in, carcass_d - 35.0 - t),
                        z0,
                        w_in,
                        t,
                        upper_finger_gap,
                    )
                else:
                    _add_part(f"P_{mod.id}_{tier_tag}_BOTTOM", mod.id, group_thung, "BOTTOM_PANEL", "MDF_THUNG", x0 + t, 0.0, z0, w_in, carcass_d, t)
                    _add_part(f"P_{mod.id}_{tier_tag}_TOP", mod.id, group_thung, "TOP_PANEL", "MDF_THUNG", x0 + t, 0.0, z0 + h0 - t, w_in, carcass_d, t)
                    back_h = h0 - 2.0 * t
                    if back_h > 0.0:
                        _add_part(f"P_{mod.id}_{tier_tag}_BACK", mod.id, group_thung, "BACK_PANEL", "MDF_THUNG", x0 + t, back_recess, z0 + t, w_in, t_back, back_h)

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
            outer_box_x = x0 + t + slide_clr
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
                        x0 + t,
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
                drw_x = x0 + t + spacer_w + gap
                drw_w = max(10.0, w_in - 2.0 * spacer_w - 2.0 * gap)
            else:
                drw_x = x0 + t + gap
                drw_w = max(10.0, w_in - 2.0 * gap)
            slide_clr = 13.0
            box_w = drw_w - 2.0 * slide_clr
            box_d = max(40.0, drw_d - t)
            box_h = max(60.0, drawer_face_h - 25.0)
            bottom_t = 9.0
            for i in range(n_drw):
                z_drw = z_lower + t + gap + i * step_z
                if z_drw + drawer_face_h <= inner_top_z:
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
                _add_part(
                    f"P_{mod.id}_DRW_SPACER_L",
                    mod.id,
                    group_ngan_keo,
                    "DRAWER_HINGE_SPACER",
                    "MDF_THUNG",
                    x0 + t,
                    y_in,
                    z_lower + t,
                    spacer_w,
                    d_in,
                    inner_drw_zone_h,
                )
                _add_part(
                    f"P_{mod.id}_DRW_SPACER_R",
                    mod.id,
                    group_ngan_keo,
                    "DRAWER_HINGE_SPACER",
                    "MDF_THUNG",
                    x0 + t + w_in - spacer_w,
                    y_in,
                    z_lower + t,
                    spacer_w,
                    d_in,
                    inner_drw_zone_h,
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
                    x0 + t,
                    y_in,
                    z_cap,
                    w_in,
                    d_in,
                    t,
                )

        avail_bottom_z = inner_bottom_z + drawers_zone_h
        avail_h = inner_top_z - avail_bottom_z

        if mod.role == "SHELVES" and w_in > 0.0 and avail_h > 4.0 * t + 50.0:
            step = avail_h / 5.0
            for idx in range(1, 5):
                z_sh = avail_bottom_z + idx * step - t / 2.0
                _add_part(
                    f"P_{mod.id}_SHELF_{idx}",
                    mod.id,
                    group_thung,
                    "SHELF",
                    "MDF_THUNG",
                    x0 + t,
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
                    x0 + t,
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
                        x0 + t,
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
                            x0 + t,
                            rod_y,
                            rod_z_2,
                            w_in,
                            25.0,
                            25.0,
                        )

        # 3. Cánh tủ rời
        if mod_door_type == "SLIDING":
            w_slide = w / 2.0 + 10.0
            y1 = d_outer - t
            y2 = d_outer - 2.0 * t - 8.0
            for tier_tag, z0, h0 in tiers:
                tier_z0 = z0 + outer_drawers_h if tier_tag == "LOW" and outer_drawers_h > 0.0 else z0
                tier_h0 = h0 - outer_drawers_h if tier_tag == "LOW" and outer_drawers_h > 0.0 else h0
                door_h = tier_h0 - gap
                if door_h <= 0.0:
                    continue
                z_door = tier_z0 + gap / 2.0
                _add_part(f"P_{mod.id}_{tier_tag}_SLIDE_1", mod.id, group_canh_go, "SLIDING_DOOR", "MDF_CANH", x0, y1, z_door, w_slide, t, door_h)
                _add_part(f"P_{mod.id}_{tier_tag}_SLIDE_2", mod.id, group_canh_go, "SLIDING_DOOR", "MDF_CANH", x0 + w - w_slide, y2, z_door, w_slide, t, door_h)
        else:
            n_doors = mod.door_count if mod.door_count is not None else (2 if w > 550.0 else 1)
            if n_doors >= 1:
                door_w = (w - n_doors * gap) / n_doors
                y_door = d_outer - t
                for tier_tag, z0, h0 in tiers:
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
                        x_door = x0 + gap / 2.0 + idx * (door_w + gap)
                        d_num = idx + 1
                        if is_glass_tier:
                            fw = min(40.0, door_w / 3.0, door_h / 3.0)
                            inner_gw = door_w - 2.0 * fw
                            inner_gh = door_h - 2.0 * fw
                            _add_part(f"P_{mod.id}_{tier_tag}_DOOR_{d_num}_FRM_L", mod.id, group_canh_kinh, "DOOR_GLASS_FRAME", "NHOM_KHUNG", x_door, y_door, z_door, fw, t, door_h)
                            _add_part(f"P_{mod.id}_{tier_tag}_DOOR_{d_num}_FRM_R", mod.id, group_canh_kinh, "DOOR_GLASS_FRAME", "NHOM_KHUNG", x_door + door_w - fw, y_door, z_door, fw, t, door_h)
                            _add_part(f"P_{mod.id}_{tier_tag}_DOOR_{d_num}_FRM_B", mod.id, group_canh_kinh, "DOOR_GLASS_FRAME", "NHOM_KHUNG", x_door + fw, y_door, z_door, inner_gw, t, fw)
                            _add_part(f"P_{mod.id}_{tier_tag}_DOOR_{d_num}_FRM_T", mod.id, group_canh_kinh, "DOOR_GLASS_FRAME", "NHOM_KHUNG", x_door + fw, y_door, z_door + door_h - fw, inner_gw, t, fw)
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
                            _add_part(f"P_{mod.id}_{tier_tag}_DOOR_{d_num}", mod.id, group_canh_go, door_role, "MDF_CANH", x_door, y_door, z_door, door_w, t, door_h)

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
    if spec.cabinet_type != "wardrobe":
        raise NotImplementedError(f"GĐ 1 chỉ hỗ trợ cabinet_type='wardrobe', nhận: {spec.cabinet_type}")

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
    span_x = left_wall_filler
    span_w = max(10.0, total_w - left_wall_filler - right_wall_filler)

    # Chân tủ (lọt lòng giữa 2 nẹp tường tránh Z-fighting)
    if plinth_height > 0.0:
        parts.append(
            PartIR(
                id="P_PLINTH",
                module_id=None,
                group=group_thung,
                role="PLINTH",
                material_group="MDF_THUNG",
                geom_type="BOX",
                origin=Point3D(x=span_x, y=0.0, z=base_z),
                size=Size3D(w=span_w, d=max(10.0, d_outer - 50.0), h=plinth_height),
                pivot_mode="MIN_CORNER",
            )
        )

    # Phào trần (lọt lòng giữa 2 nẹp tường tránh Z-fighting)
    if top_filler > 0.0:
        parts.append(
            PartIR(
                id="P_TOP_FILLER",
                module_id=None,
                group=group_thung,
                role="TOP_FILLER",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=span_x, y=0.0, z=z_top),
                size=Size3D(w=span_w, d=d_outer, h=top_filler),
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
        z_lower=z_lower,
        lower_h=lower_h,
        z_upper=z_upper,
        upper_h=upper_h,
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
