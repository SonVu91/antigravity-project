"""Bộ biên dịch hệ Tủ Bếp chữ I (v5.5.1): CabinetSpec -> CompiledCabinet (PartList IR).

Tuân thủ quy chuẩn xưởng MỘC v5.5.1 (Task 23):
- Ván thùng/cánh 17.0mm, hậu tủ & đáy ngăn kéo 8.0mm.
- Hồi chung 17.0mm (Shared Partition — ZERO vách đôi 34mm) cho cả tầng BASE và UPPER.
- Chân đế & phào nóc rỗng ghép ván 17.0mm (không xuyên hồi, không dựng khối đặc).
- Bếp dưới dùng 2 thanh giằng đỉnh thay tấm nóc đặc; khoang SINK dùng nhựa chống nước WPB_THUNG.
- Mặt đá (DA_MAT_BEP) và kính ốp bếp (KINH_OP_BEP) tách riêng khỏi ván gỗ ABF.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.config_loader import resolve_cabinet_params
from agents.schemas import (
    AuditItem,
    AuditReport,
    CabinetSpec,
    CompiledCabinet,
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
    return moc_cabinet_id.strip() or "TB01"


def compile_kitchen(spec: CabinetSpec, base_dir: Optional[Path] = None) -> CompiledCabinet:
    """Biên dịch `CabinetSpec` tủ bếp chữ I thành `CompiledCabinet` (PartList IR v5.5.1)."""
    if spec.cabinet_type != "kitchen":
        raise ValueError(f"compile_kitchen chỉ hỗ trợ cabinet_type='kitchen', nhận: {spec.cabinet_type}")
    if spec.placement.shape != "I_SHAPE":
        raise NotImplementedError("Task 23 chỉ hỗ trợ tủ bếp chữ I (I_SHAPE).")

    resolved = resolve_cabinet_params(spec, base_dir=base_dir)
    prefix = _extract_prefix(spec.moc_cabinet_id)

    group_base = f"{prefix}_BEP_DUOI"
    group_upper = f"{prefix}_BEP_TREN"
    group_canh = f"{prefix}_CANH_GO"
    group_ngan_keo = f"{prefix}_NGAN_KEO"
    group_da_kinh = f"{prefix}_DA_KINH"
    group_phu_kien = f"{prefix}_PHU_KIEN"

    t = float(resolved.get("board_thickness", 17.0))
    back_t = float(resolved.get("back_panel_thickness", 8.0))
    back_recess = float(resolved.get("back_panel_recess", 10.0))
    gap = float(resolved.get("door_gap", 2.0))
    counter_h = float(resolved.get("counter_height", 820.0))
    stone_t = float(resolved.get("stone_thickness", 20.0))
    stone_overhang = float(resolved.get("stone_front_overhang", 15.0))
    plinth_h = float(resolved.get("plinth_height", 100.0))
    plinth_recess = float(resolved.get("plinth_recess", 50.0))
    backsplash_h = float(resolved.get("backsplash_height", 620.0))
    upper_h = float(resolved.get("upper_height", 800.0))
    top_filler = float(resolved.get("top_filler", 50.0))
    left_wall_filler = float(resolved.get("left_wall_filler", 0.0))
    right_wall_filler = float(resolved.get("right_wall_filler", 0.0))
    dishwasher_min_h = float(resolved.get("dishwasher_clear_height_min", 815.0))

    seg = spec.placement.segments[0]
    base_d = float(seg.base_depth)
    upper_d = float(seg.upper_depth or resolved.get("upper_depth", 350.0))
    base_z = float(spec.placement.base_z)

    base_mods = [m for m in spec.modules if m.tier == "BASE"]
    upper_mods = [m for m in spec.modules if m.tier == "UPPER"]
    other_mods = [m for m in spec.modules if m.tier not in {"BASE", "UPPER"}]

    audit_items: List[AuditItem] = []
    for om in other_mods:
        audit_items.append(
            AuditItem(
                code=f"UNSUPPORTED_TIER:{om.id}",
                level="WARN",
                message=f"Task 23 tạm bỏ qua module {om.id} có tier='{om.tier}' (chỉ biên dịch BASE và UPPER).",
                module_id=om.id,
            )
        )

    if not base_mods and not upper_mods:
        raise ValueError("Tủ bếp chữ I bắt buộc có ít nhất 1 module thuộc tầng BASE hoặc UPPER.")

    # Cao độ chuẩn (mm)
    z_base_floor = base_z + plinth_h
    z_base_top = base_z + counter_h - stone_t
    if base_mods and z_base_top <= z_base_floor + 2.0 * t:
        raise ValueError(
            f"Chiều cao thùng bếp dưới không hợp lệ: z_base_top={z_base_top:.1f}mm "
            f"<= z_base_floor + 2*t ({z_base_floor + 2.0 * t:.1f}mm)."
        )

    z_stone_bot = z_base_top
    z_stone_top = base_z + counter_h
    z_bs_bot = z_stone_top
    z_bs_top = z_stone_top + backsplash_h
    z_upp_bot = z_bs_top
    z_upp_top = z_upp_bot + upper_h

    parts: List[PartIR] = []

    def _add_part(
        pid: str,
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
        parts.append(
            PartIR(
                id=pid,
                module_id=module_id,
                group=group,
                role=role,
                material_group=material_group,
                geom_type="BOX",
                origin=Point3D(x=round(x, 3), y=round(y, 3), z=round(z, 3)),
                size=Size3D(w=round(w, 3), d=round(d, 3), h=round(h, 3)),
                pivot_mode="MIN_CORNER",
                skp_export=True,
                max_only=False,
            )
        )

    start_x = left_wall_filler

    # ------------------------------------------------------------------
    # 1. TẦNG BẾP DƯỚI (BASE)
    # ------------------------------------------------------------------
    base_carcass_d = base_d - t
    if base_mods and base_carcass_d <= 2.0 * t:
        raise ValueError(f"Chiều sâu thùng bếp dưới quá nhỏ: {base_carcass_d:.1f}mm.")

    base_cursor_x = start_x
    prev_has_right_side = False
    brace_counter = 0
    base_summaries: List[Dict[str, Any]] = []

    for mod in base_mods:
        x0 = base_cursor_x
        w = float(mod.width)
        role_u = str(mod.role or "").strip().upper()
        mat_carcass = "WPB_THUNG" if role_u == "SINK" else "MDF_THUNG"

        if role_u == "DISHWASHER":
            clear_h = z_base_top - base_z
            if clear_h < dishwasher_min_h:
                audit_items.append(
                    AuditItem(
                        code=f"DISHWASHER_CLEAR_HEIGHT:{mod.id}",
                        level="WARN",
                        message=(
                            f"Khoang máy rửa bát {mod.id} có chiều cao lọt lòng {clear_h:.1f}mm "
                            f"< {dishwasher_min_h:.1f}mm; khuyến nghị nâng counter_height lên 850mm."
                        ),
                        module_id=mod.id,
                    )
                )
            base_summaries.append(
                {
                    "id": mod.id,
                    "tier": "BASE",
                    "role": role_u,
                    "w_outer": w,
                    "w_inner": w,
                }
            )
            prev_has_right_side = False
            base_cursor_x += w
            continue

        has_left_side = not prev_has_right_side
        has_right_side = True
        x_in = x0 + (t if has_left_side else 0.0)
        w_in = w - (t if has_left_side else 0.0) - (t if has_right_side else 0.0)
        if w_in <= 10.0:
            raise ValueError(f"Khoang bếp dưới {mod.id} quá hẹp (w={w:.1f}mm, w_in={w_in:.1f}mm).")

        # Hồi đứng lao thẳng xuống sàn chịu tải mặt đá
        h_side = z_base_top - base_z
        if has_left_side:
            _add_part(
                f"P_{mod.id}_SIDE_L",
                mod.id,
                group_base,
                "SIDE_LEFT",
                mat_carcass,
                x0,
                0.0,
                base_z,
                t,
                base_carcass_d,
                h_side,
            )
        _add_part(
            f"P_{mod.id}_SIDE_R",
            mod.id,
            group_base,
            "SIDE_RIGHT",
            mat_carcass,
            x0 + w - t,
            0.0,
            base_z,
            t,
            base_carcass_d,
            h_side,
        )
        prev_has_right_side = True

        # Đáy thùng
        _add_part(
            f"P_{mod.id}_BOTTOM",
            mod.id,
            group_base,
            "BOTTOM_PANEL",
            mat_carcass,
            x_in,
            0.0,
            z_base_floor,
            w_in,
            base_carcass_d,
            t,
        )

        # 2 thanh giằng đỉnh bếp dưới (sâu 80mm x dày 17mm)
        stretcher_d = min(80.0, base_carcass_d / 3.0)
        _add_part(
            f"P_{mod.id}_TOP_STRETCHER_BACK",
            mod.id,
            group_base,
            "TOP_STRETCHER_BACK",
            mat_carcass,
            x_in,
            0.0,
            z_base_top - t,
            w_in,
            stretcher_d,
            t,
        )
        _add_part(
            f"P_{mod.id}_TOP_STRETCHER_FRONT",
            mod.id,
            group_base,
            "TOP_STRETCHER_FRONT",
            mat_carcass,
            x_in,
            max(0.0, base_carcass_d - stretcher_d),
            z_base_top - t,
            w_in,
            stretcher_d,
            t,
        )

        # Hậu bếp dưới
        if role_u == "SINK":
            # Thanh giằng hậu đứng 100mm x 17mm ở đỉnh để thoáng đường cấp/thoát nước
            sink_rail_h = min(100.0, z_base_top - z_base_floor - 2.0 * t)
            _add_part(
                f"P_{mod.id}_BACK_STRETCHER",
                mod.id,
                group_base,
                "BACK_STRETCHER",
                mat_carcass,
                x_in,
                0.0,
                z_base_top - t - sink_rail_h,
                w_in,
                t,
                sink_rail_h,
            )
        else:
            back_h = z_base_top - z_base_floor - 2.0 * t
            _add_part(
                f"P_{mod.id}_BACK",
                mod.id,
                group_base,
                "BACK_PANEL",
                mat_carcass,
                x_in,
                back_recess,
                z_base_floor + t,
                w_in,
                back_t,
                back_h,
            )

        # Chân đế rỗng lọt lòng (không xuyên hồi)
        if plinth_h > 0.0:
            plinth_d = max(100.0, base_carcass_d - plinth_recess)
            _add_part(
                f"P_{mod.id}_PLINTH",
                mod.id,
                group_base,
                "PLINTH",
                "MDF_CANH",
                x_in,
                max(0.0, plinth_d - t),
                base_z,
                w_in,
                t,
                plinth_h,
            )
            _add_part(
                f"P_{mod.id}_PLINTH_BACK",
                mod.id,
                group_base,
                "PLINTH",
                mat_carcass,
                x_in,
                0.0,
                base_z,
                w_in,
                t,
                plinth_h,
            )
            if w_in > 600.0 and plinth_d > 2.0 * t + 10.0:
                brace_d = plinth_d - 2.0 * t
                n_inner = max(1, math.ceil(w_in / 550.0) - 1)
                for k_brace in range(1, n_inner + 1):
                    brace_counter += 1
                    brace_x = x_in + (w_in * k_brace / (n_inner + 1)) - t / 2.0
                    _add_part(
                        f"P_{mod.id}_PLINTH_BRACE_{brace_counter}",
                        mod.id,
                        group_base,
                        "PLINTH",
                        mat_carcass,
                        brace_x,
                        t,
                        base_z,
                        t,
                        brace_d,
                        plinth_h,
                    )

        # Nội thất khoang & Mặt cánh/ngăn kéo
        n_drawers = (
            int(mod.drawer_count)
            if mod.drawer_count is not None
            else (2 if role_u in {"COOKTOP", "DRAWER_BANK"} else 0)
        )
        front_h = z_base_top - z_base_floor

        if n_drawers > 0:
            finger_gap = 25.0
            face_w = max(20.0, w - gap)
            x_face = x0 + gap / 2.0
            face_h = (front_h - n_drawers * finger_gap) / n_drawers
            if face_h <= 20.0:
                finger_gap = gap
                face_h = (front_h - n_drawers * finger_gap) / n_drawers

            slide_clr = 13.0
            box_x = x_in + slide_clr
            box_w = w_in - 2.0 * slide_clr
            box_d = min(450.0, max(200.0, base_carcass_d - back_recess - back_t - 30.0))
            box_y = max(back_recess + back_t + 5.0, base_carcass_d - box_d)
            box_h = max(80.0, min(180.0, face_h - 45.0))

            for d_idx in range(n_drawers):
                d_num = d_idx + 1
                face_z = z_base_floor + d_idx * (face_h + finger_gap)
                _add_part(
                    f"P_{mod.id}_DRW_{d_num}_FACE",
                    mod.id,
                    group_ngan_keo,
                    "OUTER_DRAWER_BOX",
                    "MDF_CANH",
                    x_face,
                    base_carcass_d,
                    face_z,
                    face_w,
                    t,
                    face_h,
                )
                if box_w > 2.0 * t + 20.0 and box_d > 2.0 * t + 20.0:
                    box_z = face_z + 20.0
                    inner_bw = box_w - 2.0 * t
                    _add_part(
                        f"P_{mod.id}_DRW_{d_num}_SIDE_L",
                        mod.id,
                        group_ngan_keo,
                        "DRAWER_SIDE_L",
                        "MDF_THUNG",
                        box_x,
                        box_y,
                        box_z,
                        t,
                        box_d,
                        box_h,
                    )
                    _add_part(
                        f"P_{mod.id}_DRW_{d_num}_SIDE_R",
                        mod.id,
                        group_ngan_keo,
                        "DRAWER_SIDE_R",
                        "MDF_THUNG",
                        box_x + box_w - t,
                        box_y,
                        box_z,
                        t,
                        box_d,
                        box_h,
                    )
                    _add_part(
                        f"P_{mod.id}_DRW_{d_num}_BACK",
                        mod.id,
                        group_ngan_keo,
                        "DRAWER_BACK",
                        "MDF_THUNG",
                        box_x + t,
                        box_y,
                        box_z,
                        inner_bw,
                        t,
                        box_h,
                    )
                    _add_part(
                        f"P_{mod.id}_DRW_{d_num}_SUBFRONT",
                        mod.id,
                        group_ngan_keo,
                        "DRAWER_SUBFRONT",
                        "MDF_THUNG",
                        box_x + t,
                        box_y + box_d - t,
                        box_z,
                        inner_bw,
                        t,
                        box_h,
                    )
                    _add_part(
                        f"P_{mod.id}_DRW_{d_num}_BOTTOM",
                        mod.id,
                        group_ngan_keo,
                        "DRAWER_BOTTOM",
                        "MDF_THUNG",
                        box_x + t,
                        box_y + t,
                        box_z,
                        inner_bw,
                        box_d - 2.0 * t,
                        back_t,
                    )
        else:
            # Đợt giữa cho khoang thường (trừ SINK và SPICE_RACK)
            if role_u not in {"SINK", "SPICE_RACK"}:
                shelf_y = back_recess + back_t
                shelf_d = max(50.0, (base_carcass_d - 30.0) - shelf_y)
                shelf_z = z_base_floor + t + (z_base_top - z_base_floor - 2.0 * t) / 2.0 - t / 2.0
                _add_part(
                    f"P_{mod.id}_SHELF_1",
                    mod.id,
                    group_base,
                    "SHELF",
                    mat_carcass,
                    x_in,
                    shelf_y,
                    shelf_z,
                    w_in,
                    shelf_d,
                    t,
                )

            n_doors = mod.door_count if mod.door_count is not None else (2 if w > 550.0 else 1)
            if n_doors > 0:
                door_w = (w - n_doors * gap) / n_doors
                door_h = front_h - gap
                door_z = z_base_floor + gap / 2.0
                for d_idx in range(n_doors):
                    d_num = d_idx + 1
                    door_x = x0 + gap / 2.0 + d_idx * (door_w + gap)
                    _add_part(
                        f"P_{mod.id}_DOOR_{d_num}",
                        mod.id,
                        group_canh,
                        "DOOR_WOOD",
                        "MDF_CANH",
                        door_x,
                        base_carcass_d,
                        door_z,
                        door_w,
                        t,
                        door_h,
                    )
                    handle_w = 14.0
                    handle_d = 22.0
                    handle_h = min(160.0, max(60.0, door_h - 80.0))
                    handle_x = (
                        door_x + 35.0
                        if (n_doors > 1 and d_idx % 2 == 1)
                        else door_x + door_w - 35.0 - handle_w
                    )
                    handle_z = door_z + door_h - handle_h - 40.0
                    _add_part(
                        f"P_{mod.id}_HANDLE_{d_num}",
                        mod.id,
                        group_phu_kien,
                        "DOOR_HANDLE",
                        "INOX_PHU_KIEN",
                        handle_x,
                        base_carcass_d + t,
                        handle_z,
                        handle_w,
                        handle_d,
                        handle_h,
                    )

        base_summaries.append(
            {
                "id": mod.id,
                "tier": "BASE",
                "role": role_u,
                "w_outer": w,
                "w_inner": round(w_in, 2),
            }
        )
        base_cursor_x += w

    total_base_w = round(base_cursor_x - start_x, 3)

    # ------------------------------------------------------------------
    # 2. MẶT ĐÁ BẾP (COUNTERTOP) & KÍNH ỐP BẾP (BACKSPLASH)
    # ------------------------------------------------------------------
    if base_mods and total_base_w > 0.0:
        _add_part(
            "P_COUNTERTOP",
            None,
            group_da_kinh,
            "COUNTERTOP",
            "DA_MAT_BEP",
            start_x,
            0.0,
            z_stone_bot,
            total_base_w,
            base_d + stone_overhang,
            stone_t,
        )

    if base_mods and upper_mods and total_base_w > 0.0 and backsplash_h > 0.0:
        _add_part(
            "P_BACKSPLASH",
            None,
            group_da_kinh,
            "BACKSPLASH",
            "KINH_OP_BEP",
            start_x,
            0.0,
            z_bs_bot,
            total_base_w,
            8.0,
            backsplash_h,
        )

    # ------------------------------------------------------------------
    # 3. TẦNG BẾP TRÊN (UPPER)
    # ------------------------------------------------------------------
    upper_carcass_d = upper_d - t
    if upper_mods and upper_carcass_d <= 2.0 * t:
        raise ValueError(f"Chiều sâu thùng bếp trên quá nhỏ: {upper_carcass_d:.1f}mm.")

    upper_cursor_x = start_x
    upper_summaries: List[Dict[str, Any]] = []

    for idx, mod in enumerate(upper_mods):
        x0 = upper_cursor_x
        w = float(mod.width)
        role_u = str(mod.role or "").strip().upper()
        has_left_side = idx == 0
        x_in = x0 + (t if has_left_side else 0.0)
        w_in = w - (2.0 * t if has_left_side else t)
        if w_in <= 10.0:
            raise ValueError(f"Khoang bếp trên {mod.id} quá hẹp (w={w:.1f}mm, w_in={w_in:.1f}mm).")

        # Hồi chung 17mm
        if has_left_side:
            _add_part(
                f"P_{mod.id}_SIDE_L",
                mod.id,
                group_upper,
                "SIDE_LEFT",
                "MDF_THUNG",
                x0,
                0.0,
                z_upp_bot,
                t,
                upper_carcass_d,
                upper_h,
            )
        _add_part(
            f"P_{mod.id}_SIDE_R",
            mod.id,
            group_upper,
            "SIDE_RIGHT",
            "MDF_THUNG",
            x0 + w - t,
            0.0,
            z_upp_bot,
            t,
            upper_carcass_d,
            upper_h,
        )

        # Đáy & Nóc thùng bếp trên
        _add_part(
            f"P_{mod.id}_BOTTOM",
            mod.id,
            group_upper,
            "BOTTOM_PANEL",
            "MDF_THUNG",
            x_in,
            0.0,
            z_upp_bot,
            w_in,
            upper_carcass_d,
            t,
        )
        _add_part(
            f"P_{mod.id}_TOP",
            mod.id,
            group_upper,
            "TOP_PANEL",
            "MDF_THUNG",
            x_in,
            0.0,
            z_upp_top - t,
            w_in,
            upper_carcass_d,
            t,
        )

        # Hậu bếp trên 8mm thụt 10mm
        u_back_h = upper_h - 2.0 * t
        _add_part(
            f"P_{mod.id}_BACK",
            mod.id,
            group_upper,
            "BACK_PANEL",
            "MDF_THUNG",
            x_in,
            back_recess,
            z_upp_bot + t,
            w_in,
            back_t,
            u_back_h,
        )

        # Đợt giữa cho khoang thường (trừ HOOD và DISH_RACK)
        if role_u not in {"HOOD", "DISH_RACK"}:
            u_shelf_y = back_recess + back_t
            u_shelf_d = max(50.0, upper_carcass_d - u_shelf_y - 15.0)
            u_shelf_z = z_upp_bot + upper_h / 2.0 - t / 2.0
            _add_part(
                f"P_{mod.id}_SHELF_1",
                mod.id,
                group_upper,
                "SHELF",
                "MDF_THUNG",
                x_in,
                u_shelf_y,
                u_shelf_z,
                w_in,
                u_shelf_d,
                t,
            )

        # Cánh bếp trên vát 45° kéo dài xuống dưới đáy thùng 15mm để móc tay
        n_doors = mod.door_count if mod.door_count is not None else (2 if w > 550.0 else 1)
        if n_doors > 0:
            door_drop = 15.0
            door_w = (w - n_doors * gap) / n_doors
            door_h = upper_h + door_drop - gap / 2.0
            door_z = z_upp_bot - door_drop
            for d_idx in range(n_doors):
                d_num = d_idx + 1
                door_x = x0 + gap / 2.0 + d_idx * (door_w + gap)
                _add_part(
                    f"P_{mod.id}_DOOR_{d_num}",
                    mod.id,
                    group_canh,
                    "DOOR_BEVELED_45",
                    "MDF_CANH",
                    door_x,
                    upper_carcass_d,
                    door_z,
                    door_w,
                    t,
                    door_h,
                )

        upper_summaries.append(
            {
                "id": mod.id,
                "tier": "UPPER",
                "role": role_u,
                "w_outer": w,
                "w_inner": round(w_in, 2),
            }
        )
        upper_cursor_x += w

    total_upper_w = round(upper_cursor_x - start_x, 3)

    # ------------------------------------------------------------------
    # 4. PHÀO NÓC RỖNG (TOP_FILLER — 2 tấm 17mm, không dựng khối đặc)
    # ------------------------------------------------------------------
    if top_filler > 0.0 and upper_mods and total_upper_w > 0.0:
        _add_part(
            "P_UPPER_TOP_FILLER_FRONT",
            None,
            group_upper,
            "TOP_FILLER",
            "MDF_CANH",
            start_x,
            max(0.0, upper_d - t),
            z_upp_top,
            total_upper_w,
            t,
            top_filler,
        )
        _add_part(
            "P_UPPER_TOP_FILLER_BACK",
            None,
            group_upper,
            "TOP_FILLER",
            "MDF_THUNG",
            start_x,
            0.0,
            z_upp_top,
            total_upper_w,
            t,
            top_filler,
        )

    # ------------------------------------------------------------------
    # 5. AUDIT REPORT & SUMMARY 2D
    # ------------------------------------------------------------------
    audit_status = "OK"
    if any(it.level == "BLOCK" for it in audit_items):
        audit_status = "BLOCK"
    elif any(it.level == "CONFIRM_REQUIRED" for it in audit_items):
        audit_status = "CONFIRM_REQUIRED"
    elif any(it.level == "WARN" for it in audit_items):
        audit_status = "WARN"

    audit_report = AuditReport(status=audit_status, items=audit_items)

    total_width = round(max(total_base_w, total_upper_w) + left_wall_filler + right_wall_filler, 2)
    max_depth = round(base_d + stone_overhang if base_mods else upper_d, 2)
    total_height = round(
        (z_upp_top + (top_filler if top_filler > 0.0 else 0.0) - base_z)
        if upper_mods
        else (z_stone_top - base_z),
        2,
    )

    summary_2d = Summary2D(
        plan_2d={
            "shape": spec.placement.shape,
            "segments": [s.id for s in spec.placement.segments],
            "total_width": total_width,
            "max_depth": max_depth,
            "total_height": total_height,
            "module_count": len(base_mods) + len(upper_mods),
            "base_depth": base_d,
            "upper_depth": upper_d,
            "counter_height": counter_h,
        },
        elevations=[
            {
                "segment_id": seg.id,
                "length": float(seg.length),
                "w_base_total": total_base_w,
                "w_upper_total": total_upper_w,
                "base_modules": base_summaries,
                "upper_modules": upper_summaries,
            }
        ],
    )

    return CompiledCabinet(
        moc_cabinet_id=spec.moc_cabinet_id,
        schema_version=spec.schema_version,
        ceiling_height=spec.ceiling_height,
        drawing_status=spec.drawing_status,
        pending_confirmations=list(spec.pending_confirmations),
        world_transform=spec.placement.world_transform,
        parts=parts,
        mep_points=[],
        audit_report=audit_report,
        summary_2d=summary_2d,
    )
