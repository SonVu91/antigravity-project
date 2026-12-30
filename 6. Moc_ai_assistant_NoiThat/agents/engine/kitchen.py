"""Biên dịch hệ Tủ Bếp (chữ I & chữ L, hút mùi, tủ lạnh, tủ đồ khô, lò nướng dưới, MEP bếp)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from agents.catalog_loader import CatalogItem, get_item_by_code, validate_item_fit
from agents.config_loader import resolve_module_params
from agents.engine.core import (
    Cell,
    CompileContext,
    _apply_flush_outer_end_panels,
    _build_countertop_and_backsplash,
    _compile_tier,
    _make_beveled_door_45,
    _make_box,
    _transform_part_to_segment,
    _transform_point_to_segment,
)
from agents.schemas import (
    AuditItem,
    MepPoint,
    ModuleSpec,
    OpeningSymbol,
    PartIR,
    Point3D,
    Size3D,
)


def _apply_upper_l_corner_flush_join(
    parts_list: List[PartIR],
    seg_length: float,
    upper_blind_d: float,
    ceiling_blind_d: float,
    upper_carcass_d: float,
    ceiling_carcass_d: float,
    board_t: float,
    door_gap: float,
    corner_clearance_mm: float = 2.0,
    seg_prefix: str = "",
) -> None:
    """Xử lý góc giao chữ L không nẹp cho tủ bếp trên T1 & Tầng kịch trần T2 trên SEG_1 (chuẩn SX Bep aNguyen).

    - Bỏ tấm CORNER_SEAL (tránh tạo 2 vạch dọc song song); kéo rộng cánh SEG_1 sát cách mặt cánh SEG_2
      đúng `corner_clearance_mm` (2.0mm) để chỉ còn 1 đường chỉ khe mảnh 2mm, mở cánh không va nhau.
    - Cắt dừng `JOINT_BLOCKER_60` tại mép thanh hông giả (`x = blind_x0`) để **thanh hông giả đứng 100mm**
      (`_CORNER_HINGE_STILE_100`, vật liệu `MDF_CANH`) kéo thẳng kịch xuống tấm nóc T1 / đáy khoang.
    - Đóng kín 100% mặt trước phần góc khuất (`_CORNER_BLIND_FACE`), không còn khe hở ruột thùng.
    - Cắt gọn phào trần trước (`TOP_FILLER_FRONT`) dừng đúng tại `blind_x0` chạm khít vuông 90° với phào SEG_2,
      giữ phào sau (`TOP_FILLER_BACK`) kín góc tường sau không bị lòi đoạn thừa.
    """
    door_roles = {"DOOR_WOOD", "DOOR_BEVELED_45"}
    tier_configs = (
        ("KITCHEN_UPPER", float(upper_blind_d), float(upper_carcass_d)),
        ("KITCHEN_CEILING", float(ceiling_blind_d), float(ceiling_carcass_d)),
    )

    to_remove: Set[int] = set()
    to_add: List[PartIR] = []
    hinge_stile_d = 100.0

    for grp_name, blind_d, carcass_d in tier_configs:
        if blind_d <= 1.0:
            continue
        blind_x0 = round(float(seg_length) - blind_d, 2)
        door_cut_x = round(blind_x0 - float(corner_clearance_mm), 2)

        grp_doors = [
            p for p in parts_list
            if p.group == grp_name and p.role in door_roles
        ]
        if grp_doors:
            ref_door = max(grp_doors, key=lambda item: item.origin.x + item.size.w)
            seal_mat = ref_door.material_group or "MDF_CANH"
            touched_corner = False

            for p in grp_doors:
                px0 = float(p.origin.x)
                px1 = px0 + float(p.size.w)
                if px0 >= door_cut_x - 0.5:
                    to_remove.add(id(p))
                    touched_corner = True
                elif px1 > door_cut_x + 0.5:
                    new_w = round(door_cut_x - px0, 2)
                    if new_w < 80.0:
                        to_remove.add(id(p))
                    else:
                        p.size.w = new_w
                        if p.geom_type == "EXTRUDED_POLY" and p.thickness is not None:
                            p.thickness = new_w
                    touched_corner = True

            # Nếu sau khi cắt/xóa cánh góc còn khoảng trống giữa cánh ngoài cùng bên trái và door_cut_x,
            # kéo rộng cánh ngoài cùng đó chạm đúng door_cut_x (cách mặt cánh SEG_2 đúng 2mm) để không hở góc!
            if touched_corner:
                surviving_doors = [p for p in grp_doors if id(p) not in to_remove]
                if surviving_doors:
                    rightmost_door = max(surviving_doors, key=lambda item: item.origin.x + item.size.w)
                    rm_x1 = float(rightmost_door.origin.x) + float(rightmost_door.size.w)
                    gap_to_cut = door_cut_x - rm_x1
                    if gap_to_cut > 0.5:
                        new_w = round(float(rightmost_door.size.w) + gap_to_cut, 2)
                        rightmost_door.size.w = new_w
                        if rightmost_door.geom_type == "EXTRUDED_POLY" and rightmost_door.thickness is not None:
                            rightmost_door.thickness = new_w

                # 1. Cắt dừng thanh chặn khe 60mm (`JOINT_BLOCKER_60`) ngay tại mép thanh hông giả `blind_x0`
                # để thanh hông giả 100mm kéo thẳng kịch xuống tấm nóc T1 (không còn hẫng 60mm)
                for jb in parts_list:
                    if jb.group != grp_name or jb.role != "JOINT_BLOCKER_60" or jb.geom_type != "BOX":
                        continue
                    jb_x0 = float(jb.origin.x)
                    jb_x1 = jb_x0 + float(jb.size.w)
                    if jb_x0 >= blind_x0 - 0.5:
                        to_remove.add(id(jb))
                    elif jb_x1 > blind_x0 + 0.5:
                        new_jb_w = round(blind_x0 - jb_x0, 2)
                        if new_jb_w < 20.0:
                            to_remove.add(id(jb))
                        else:
                            jb.size.w = new_jb_w

                # 2. Xác định cao độ lọt lòng thùng góc (kéo kịch xuống đáy / nóc T1) để đặt thanh hông giả 100mm + tấm bịt kín góc
                grp_sides = [
                    p for p in parts_list
                    if p.group == grp_name and p.role in ("SIDE_RIGHT", "SIDE_LEFT") and p.geom_type == "BOX"
                ]
                if grp_sides:
                    ref_side = max(grp_sides, key=lambda item: item.origin.x)
                    box_z0 = float(ref_side.origin.z)
                    box_z1 = box_z0 + float(ref_side.size.h)
                    has_bottom = any(
                        p.group == grp_name and p.role == "BOTTOM_PANEL" and (p.origin.x + p.size.w) > blind_x0
                        for p in parts_list
                    )
                    inner_z0 = box_z0 + (board_t if has_bottom else 0.0)
                    inner_z1 = box_z1 - board_t
                    stile_d = min(hinge_stile_d, max(40.0, carcass_d - 30.0))
                    stile_y0 = round(carcass_d - stile_d, 2)

                    if inner_z1 - inner_z0 > 40.0:
                        # Thu gọn chiều sâu các đợt đi qua vùng góc để nhường chỗ thanh hông giả 100mm (0 va chạm AABB)
                        for sp in parts_list:
                            if sp.group != grp_name or sp.role not in ("SHELF", "SHELF_FIXED") or sp.geom_type != "BOX":
                                continue
                            s_x0 = float(sp.origin.x)
                            s_x1 = s_x0 + float(sp.size.w)
                            if s_x1 > blind_x0 + 0.5 and s_x0 < float(seg_length) - 0.5:
                                max_y1 = stile_y0 - 1.0
                                if float(sp.origin.y) + float(sp.size.d) > max_y1:
                                    sp.size.d = round(max(40.0, max_y1 - float(sp.origin.y)), 2)

                        # 2a. Thanh hông giả đứng 100mm bắt bản lề cánh mở tủ góc (đồng màu cánh MDF_CANH, kịch xuống đáy/nóc T1)
                        has_div_here = any(
                            p.group == grp_name
                            and p.role in ("DIVIDER", "SIDE_LEFT", "SIDE_RIGHT")
                            and abs(float(p.origin.x) - blind_x0) < board_t - 0.5
                            for p in parts_list
                        )
                        if not has_div_here:
                            to_add.append(
                                _make_box(
                                    part_id=f"{seg_prefix}{grp_name}_CORNER_HINGE_STILE_100",
                                    module_id=None,
                                    group=grp_name,
                                    role="DIVIDER",
                                    material_group=seal_mat,
                                    x=blind_x0,
                                    y=stile_y0,
                                    z=round(inner_z0, 2),
                                    w=round(board_t, 2),
                                    d=round(stile_d, 2),
                                    h=round(inner_z1 - inner_z0, 2),
                                )
                            )

                        # 2b. Tấm bịt kín mặt trước vùng góc khuất (từ thanh hông giả 100mm đến sát hồi phải SEG_1)
                        face_x0 = round(blind_x0 + board_t, 2)
                        face_x1 = round(float(seg_length) - board_t, 2)
                        blocking_divs = sorted(
                            (float(p.origin.x), float(p.origin.x) + float(p.size.w))
                            for p in parts_list
                            if p.group == grp_name
                            and p.role in ("DIVIDER", "SIDE_LEFT", "SIDE_RIGHT")
                            and float(p.origin.x) + float(p.size.w) > face_x0 + 0.5
                            and float(p.origin.x) < face_x1 - 0.5
                        )
                        cursor_fx = face_x0
                        seg_f_idx = 0
                        for dx0, dx1 in blocking_divs:
                            if dx0 - cursor_fx >= 15.0:
                                seg_f_idx += 1
                                to_add.append(
                                    _make_box(
                                        part_id=f"{seg_prefix}{grp_name}_CORNER_BLIND_FACE_{seg_f_idx}",
                                        module_id=None,
                                        group=grp_name,
                                        role="CORNER_FILLER",
                                        material_group="MDF_THUNG",
                                        x=round(cursor_fx, 2),
                                        y=round(carcass_d - board_t, 2),
                                        z=round(inner_z0, 2),
                                        w=round(dx0 - cursor_fx, 2),
                                        d=round(board_t, 2),
                                        h=round(inner_z1 - inner_z0, 2),
                                    )
                                )
                            cursor_fx = max(cursor_fx, dx1)
                        if face_x1 - cursor_fx >= 15.0:
                            seg_f_idx += 1
                            to_add.append(
                                _make_box(
                                    part_id=f"{seg_prefix}{grp_name}_CORNER_BLIND_FACE_{seg_f_idx}",
                                    module_id=None,
                                    group=grp_name,
                                    role="CORNER_FILLER",
                                    material_group="MDF_THUNG",
                                    x=round(cursor_fx, 2),
                                    y=round(carcass_d - board_t, 2),
                                    z=round(inner_z0, 2),
                                    w=round(face_x1 - cursor_fx, 2),
                                    d=round(board_t, 2),
                                    h=round(inner_z1 - inner_z0, 2),
                                )
                            )

                        # Bỏ hoàn toàn thanh nẹp 8cm (_CORNER_GAP_FILLER_80 — chuẩn SX Bep aNguyen):
                        # thùng SEG_2 được kéo áp sát 0.00mm vào mặt trước thùng SEG_1 nên không còn khe hở 19mm ở gầm.

        # 3. Cắt gọn phào trần: chỉ cắt TOP_FILLER_FRONT dừng đúng tại `blind_x0` (chạm khít vuông 90° với phào SEG_2);
        # giữ TOP_FILLER_BACK chạy kín tường sau tới L1, bỏ hồi phào phải nằm trong vùng góc
        for p in parts_list:
            if p.group != grp_name or p.role != "TOP_FILLER" or p.geom_type != "BOX":
                continue
            if "_TOP_FILLER_BACK" in p.id:
                continue
            if "_TOP_FILLER_SIDE_" in p.id:
                if float(p.origin.x) >= blind_x0 - 0.5:
                    to_remove.add(id(p))
                continue
            px0 = float(p.origin.x)
            px1 = px0 + float(p.size.w)
            if px0 >= blind_x0 - 0.5:
                to_remove.add(id(p))
            elif px1 > blind_x0 + 0.5:
                new_w = round(blind_x0 - px0, 2)
                if new_w < 20.0:
                    to_remove.add(id(p))
                else:
                    p.size.w = new_w

    if to_remove:
        parts_list[:] = [p for p in parts_list if id(p) not in to_remove]
    if to_add:
        parts_list.extend(to_add)




def compile_kitchen(ctx: CompileContext) -> None:
    """Biên dịch toàn bộ hệ Tủ Bếp vào ctx (parts, mep_points, audit_items, elevation_cells)."""
    spec = ctx.spec
    params = ctx.params
    base_dir = ctx.base_dir
    board_t = ctx.board_t
    back_t = ctx.back_t
    back_recess = ctx.back_recess
    door_gap = ctx.door_gap
    finger_gap = ctx.finger_gap
    stone_t_cfg = ctx.stone_t_cfg
    stone_apron_cfg = ctx.stone_apron_cfg
    door_drop_below_apron_cfg = ctx.door_drop_below_apron_cfg
    base_door_top_drop = ctx.base_door_top_drop
    shell_builder = ctx.shell_builder
    populator = ctx.populator
    parts = ctx.parts
    mep_points = ctx.mep_points
    audit_items = ctx.audit_items
    elevation_cells = ctx.elevation_cells
    seg0 = ctx.seg0
    total_w = ctx.total_w
    ceiling_h = ctx.ceiling_h
    base_mods = ctx.base_mods
    upper_mods = ctx.upper_mods

    has_dishwasher = any(str(m.role).upper() == "DISHWASHER" for m in spec.modules if m.tier in ("BASE", "FULL"))
    default_ch = (
        float(params.get("counter_height_dishwasher", 850.0))
        if has_dishwasher
        else float(params.get("counter_height", 820.0))
    )
    counter_h = float(spec.overrides.counter_height or default_ch)
    stone_t = float(params.get("stone_thickness", 20.0))
    stone_overhang = float(params.get("stone_front_overhang", 15.0))
    plinth_h = float(params.get("plinth_height", 100.0))
    plinth_recess = float(params.get("plinth_recess", 0.0))
    plinth_flush_to_carcass = bool(params.get("plinth_flush_to_carcass", True))
    double_plinth_front = bool(params.get("plinth_double_thickness", True))
    finger_stop_top_h = float(params.get("finger_stop_top_height", 80.0))
    max_run_len = float(params.get("max_run_length_mm", 2400.0))
    wall_cleat_h = float(params.get("wall_cleat_height", 60.0))
    backsplash_h = float(params.get("backsplash_height", 620.0))
    top_filler_h = float(params.get("top_filler", 50.0))
    cf_base = float(
        spec.overrides.corner_filler_base
        if spec.overrides.corner_filler_base is not None
        else 25.0
    )
    cf_upper = float(
        spec.overrides.corner_filler_upper
        if spec.overrides.corner_filler_upper is not None
        else 0.0
    )

    is_l_shape = (
        spec.placement.shape == "L_SHAPE"
        and len(spec.placement.segments) >= 2
        and len(spec.placement.wall_polyline) >= 3
    )
    populator._corner_blind_w = (
        float(spec.placement.segments[1].base_depth) + cf_base
        if is_l_shape
        else 0.0
    )
    populator._l_direction = str(spec.overrides.l_direction or "RIGHT").upper()
    base_z0 = plinth_h
    base_z1 = counter_h - stone_t
    upper_z0 = counter_h + backsplash_h
    top_z_limit = ceiling_h - top_filler_h

    # Phân khối 3 tầng tủ bếp cao (>= 2400mm): Bếp dưới / Bếp trên (750-800mm) / Tủ kịch trần (380-550mm)
    raw_ceil_d = spec.overrides.upper_ceiling_depth
    upper_h_cfg = float(spec.overrides.upper_cabinet_height or params.get("upper_height", 800.0))
    avail_above_bs = top_z_limit - upper_z0
    enable_ceiling_tier = (
        (raw_ceil_d is None or float(raw_ceil_d) > 0.0)
        and avail_above_bs >= 1000.0
    )
    if enable_ceiling_tier:
        if avail_above_bs - upper_h_cfg < 280.0:
            upper_h_cfg = max(650.0, avail_above_bs - 350.0)
        upper_z1 = round(upper_z0 + upper_h_cfg, 2)
        ceiling_z0 = upper_z1
        ceiling_z1 = top_z_limit
    else:
        upper_z1 = top_z_limit
        ceiling_z0 = top_z_limit
        ceiling_z1 = top_z_limit

    for seg_idx, seg in enumerate(spec.placement.segments):
        p0 = spec.placement.wall_polyline[seg_idx]
        p1 = spec.placement.wall_polyline[seg_idx + 1]
        seg_rot = math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0]))
        seg_prefix = f"{seg.id}_" if is_l_shape else ""

        seg_mods = [m for m in spec.modules if m.segment_id == seg.id]
        seg_base_tall = [m for m in seg_mods if m.tier in ("BASE", "FULL", "TALL")]
        seg_upper = [m for m in seg_mods if m.tier == "UPPER"]

        seg_ceil_d = (
            float(raw_ceil_d)
            if (raw_ceil_d is not None and float(raw_ceil_d) > 0.0)
            else float(params.get("upper_t2_depth", seg.base_depth))
        )

        # Trên nhánh thứ 2 của bếp chữ L: chừa đúng vùng giao góc của nhánh 1 + nẹp góc
        # Chuẩn SX Bep aNguyen (khi cf_upper == 0): kéo thùng T1 & T2 nhánh 2 áp sát 0.00mm vào mặt trước thùng nhánh 1
        # (start_x = carcass_d_prev) để kín gầm 100%, không cần thanh nẹp 8cm; cánh đầu SEG_2 dừng cách mặt cánh SEG_1 2mm.
        prev_upper_d_ref = float(seg.upper_depth)
        prev_ceil_d_ref = seg_ceil_d
        if is_l_shape and seg_idx > 0:
            prev_seg = spec.placement.segments[seg_idx - 1]
            prev_upper_d_ref = float(prev_seg.upper_depth)
            prev_ceil_d = (
                float(raw_ceil_d)
                if (raw_ceil_d is not None and float(raw_ceil_d) > 0.0)
                else float(params.get("upper_t2_depth", prev_seg.base_depth))
            )
            prev_ceil_d_ref = prev_ceil_d
            cf_ceil = cf_upper
            base_start_x = float(prev_seg.base_depth) + cf_base
            if cf_upper <= 1e-3:
                upper_start_x = round(prev_upper_d_ref - board_t - door_gap, 2)
                ceiling_start_x = round(prev_ceil_d_ref - board_t - door_gap, 2)
                # Bù phần kéo áp sát thùng SEG_1 (board_t + door_gap) vào khoang đầu tiên của seg_upper
                # để tổng chiều dài đến cuối tường SEG_2 vẫn khớp chính xác seg.length
                if seg_upper:
                    first_u = seg_upper[0].model_copy(deep=True)
                    first_u.width = round(float(first_u.width) + (prev_upper_d_ref - upper_start_x), 2)
                    seg_upper = [first_u] + list(seg_upper[1:])
            else:
                upper_start_x = prev_upper_d_ref + cf_upper
                ceiling_start_x = prev_ceil_d_ref + cf_ceil
        else:
            prev_ceil_d = seg_ceil_d
            cf_ceil = cf_upper
            base_start_x = 0.0
            upper_start_x = 0.0
            ceiling_start_x = 0.0

        # Nếu nhánh bắt đầu bằng khối TALL (vd Tủ lạnh ở ĐẦU TRÁI), dịch upper_start_x & ceiling_start_x ra sau khối TALL
        leading_tall_w = 0.0
        for m_bt in seg_base_tall:
            if m_bt.tier == "TALL":
                leading_tall_w += float(m_bt.width)
            else:
                break
        if leading_tall_w > 0.0 and seg_upper:
            upper_total_w = sum(float(m.width) for m in seg_upper)
            if upper_start_x + leading_tall_w + upper_total_w <= float(seg.length) + 2.0:
                upper_start_x += leading_tall_w
                ceiling_start_x = max(ceiling_start_x, upper_start_x)

        seg_parts: List[PartIR] = []
        seg_mep: List[MepPoint] = []
        seg_base_cells: List[Cell] = []
        seg_upper_cells: List[Cell] = []

        # Tấm nẹp góc chữ L vuông 90° (CORNER_FILLER dày 17mm, thụt âm bằng mặt thùng — chuẩn SX Bep aNguyen)
        same_uc_depth_seg = enable_ceiling_tier and abs(seg_ceil_d - float(seg.upper_depth)) <= 2.0
        if is_l_shape and seg_idx > 0:
            prev_seg = spec.placement.segments[seg_idx - 1]
            if cf_base > 0.0:
                carcass_d_b = float(seg.base_depth) - board_t - door_gap
                seg_parts.append(
                    _make_box(
                        part_id=f"{seg_prefix}CORNER_FILLER_BASE",
                        module_id=None,
                        group="KITCHEN_BASE",
                        role="CORNER_FILLER",
                        material_group="MDF_CANH",
                        x=float(prev_seg.base_depth),
                        y=carcass_d_b - board_t,
                        z=base_z0,
                        w=cf_base,
                        d=board_t,
                        h=base_z1 - base_z0,
                    )
                )
                # Nẹp giả cánh nhỏ tại mặt cánh góc tủ dưới (MDF_CANH, bằng mặt cánh, w >= board_t chuẩn CNC ABF)
                face_cf_w = max(board_t, cf_base - 2.0 * door_gap)
                if face_cf_w <= cf_base - 1.0:
                    face_cf_x0 = float(prev_seg.base_depth) + 0.5 * (cf_base - face_cf_w)
                    top_clear_cf = (
                        max(door_gap, float(base_door_top_drop))
                        if populator.kitchen_handle_mode != "HANDLES" and base_door_top_drop > 0.0
                        else door_gap
                    )
                    face_cf_z0 = base_z0 + door_gap
                    face_cf_h = (base_z1 - top_clear_cf) - face_cf_z0
                    if face_cf_h > 40.0:
                        seg_parts.append(
                            _make_box(
                                part_id=f"{seg_prefix}CORNER_FILLER_BASE_FACE",
                                module_id=None,
                                group="KITCHEN_BASE",
                                role="CORNER_FILLER",
                                material_group="MDF_CANH",
                                x=round(face_cf_x0, 2),
                                y=round(carcass_d_b + door_gap, 2),
                                z=round(face_cf_z0, 2),
                                w=round(face_cf_w, 2),
                                d=board_t,
                                h=round(face_cf_h, 2),
                            )
                        )
                if plinth_h > 0.0:
                    seg_parts.append(
                        _make_box(
                            part_id=f"{seg_prefix}CORNER_FILLER_BASE_PLINTH",
                            module_id=None,
                            group="KITCHEN_BASE",
                            role="PLINTH",
                            material_group="MDF_THUNG",
                            x=float(prev_seg.base_depth),
                            y=carcass_d_b - board_t,
                            z=0.0,
                            w=cf_base,
                            d=board_t,
                            h=plinth_h,
                        )
                    )
            if cf_upper > 0.0 and seg_upper:
                carcass_d_u = float(seg.upper_depth) - board_t - door_gap
                seg_parts.append(
                    _make_box(
                        part_id=f"{seg_prefix}CORNER_FILLER_UPPER",
                        module_id=None,
                        group="KITCHEN_UPPER",
                        role="CORNER_FILLER",
                        material_group="MDF_CANH",
                        x=float(prev_seg.upper_depth),
                        y=carcass_d_u - board_t,
                        z=upper_z0 + board_t,
                        w=cf_upper,
                        d=board_t,
                        h=max(40.0, upper_z1 - upper_z0 - board_t),
                    )
                )
                seg_parts.append(
                    _make_box(
                        part_id=f"{seg_prefix}CORNER_FILLER_UPPER_BOTTOM",
                        module_id=None,
                        group="KITCHEN_UPPER",
                        role="BOTTOM_PANEL",
                        material_group="MDF_THUNG",
                        x=float(prev_seg.upper_depth),
                        y=0.0,
                        z=upper_z0,
                        w=cf_upper,
                        d=carcass_d_u,
                        h=board_t,
                    )
                )
            if enable_ceiling_tier and cf_ceil > 0.0 and seg_upper:
                carcass_d_c = seg_ceil_d - board_t - door_gap
                c_fill_z0 = ceiling_z0 if same_uc_depth_seg else (ceiling_z0 + board_t)
                seg_parts.append(
                    _make_box(
                        part_id=f"{seg_prefix}CORNER_FILLER_CEILING",
                        module_id=None,
                        group="KITCHEN_CEILING",
                        role="CORNER_FILLER",
                        material_group="MDF_CANH",
                        x=prev_ceil_d,
                        y=carcass_d_c - board_t,
                        z=c_fill_z0,
                        w=cf_ceil,
                        d=board_t,
                        h=max(40.0, ceiling_z1 - c_fill_z0),
                    )
                )
                if not same_uc_depth_seg:
                    seg_parts.append(
                        _make_box(
                            part_id=f"{seg_prefix}CORNER_FILLER_CEILING_BOTTOM",
                            module_id=None,
                            group="KITCHEN_CEILING",
                            role="BOTTOM_PANEL",
                            material_group="MDF_THUNG",
                            x=prev_ceil_d,
                            y=0.0,
                            z=ceiling_z0,
                            w=cf_ceil,
                            d=carcass_d_c,
                            h=board_t,
                        )
                    )
                if top_filler_h > 0.0:
                    seg_parts.append(
                        _make_box(
                            part_id=f"{seg_prefix}CORNER_FILLER_CEILING_TOP",
                            module_id=None,
                            group="KITCHEN_CEILING",
                            role="TOP_FILLER",
                            material_group="MDF_CANH",
                            x=prev_ceil_d,
                            y=carcass_d_c + door_gap,
                            z=ceiling_z1,
                            w=cf_ceil,
                            d=board_t,
                            h=top_filler_h,
                        )
                    )

        # Phân đoạn theo trục X: nhóm các khoang BASE liên tiếp và các khoang TALL riêng biệt
        cursor_x = base_start_x
        base_x_ranges: List[Tuple[float, float]] = []
        pending_base: List[ModuleSpec] = []
        pending_base_x0 = cursor_x
        run_seq = 0

        def _flush_pending_base() -> None:
            nonlocal pending_base, run_seq
            if not pending_base:
                return
            run_seq += 1
            bp, bc = _compile_tier(
                tier_name="BASE",
                group_name="KITCHEN_BASE",
                modules=pending_base,
                depth=float(seg.base_depth),
                z0=base_z0,
                z1=base_z1,
                cabinet_type="kitchen",
                use_top_rails=True,
                plinth_h=plinth_h,
                plinth_recess=plinth_recess,
                top_filler_h=0.0,
                counter_height=counter_h,
                shell_builder=shell_builder,
                populator=populator,
                audit_items=audit_items,
                base_dir=base_dir,
                start_x=pending_base_x0,
                run_prefix=f"{seg_prefix}G{run_seq}_" if (is_l_shape or run_seq > 1) else "",
                plinth_flush_to_door=(not plinth_flush_to_carcass),
                side_to_floor=True,
                double_plinth_front=double_plinth_front,
                top_finger_stop_h=finger_stop_top_h,
                max_run_length_mm=max_run_len,
            )
            seg_parts.extend(bp)
            seg_base_cells.extend(bc)
            span_w = sum(float(m.width) for m in pending_base)
            base_x_ranges.append((pending_base_x0, pending_base_x0 + span_w))
            pending_base = []

        for mod in seg_base_tall:
            if mod.tier == "TALL":
                _flush_pending_base()
                role_u = str(mod.role or "").strip().upper()
                tall_x0 = cursor_x
                tall_w = float(mod.width)
                cursor_x += tall_w

                if role_u == "FRIDGE":
                    # Khối bao tủ lạnh Side-by-Side tiêu chuẩn (Khach bep aTruong sx.skp + chốt xưởng):
                    # - Mặc định lọt lòng 1000x1800, hồi phủ sâu 700 (thùng 680, cánh lọt hồi)
                    # - Hốc tủ lạnh để trống hậu + 3 thanh giằng sau 80mm (đáy - giữa - đỉnh hốc)
                    # - Khoang giữa trên tủ lạnh: hậu 8mm, khóa nóc bằng đỉnh T1 (hoặc 2280mm), 1 cánh lật ngang (<=550mm)
                    # - Khối trên cùng: nối trực tiếp không đáy riêng + 2 thanh 60mm (chặn trước & giằng sau) + 2 cánh vát 45° khe 25mm + phào chữ U
                    cat_item = get_item_by_code(mod.hardware_code, base_dir=base_dir) if mod.hardware_code else None
                    mod_ov = mod.module_overrides or {}
                    extra_ov = spec.overrides.model_extra or {}
                    is_cavity_dim = bool(mod_ov.get("fridge_is_cavity", extra_ov.get("fridge_is_cavity", False)))
                    raw_fh = mod_ov.get("fridge_height", extra_ov.get("fridge_height"))
                    raw_fd = mod_ov.get("fridge_depth", extra_ov.get("fridge_depth"))
                    if raw_fh is not None and float(raw_fh) > 0.0:
                        fridge_h = float(raw_fh) if is_cavity_dim else (float(raw_fh) + 40.0)
                    elif cat_item is not None and cat_item.inner_h_min:
                        fridge_h = float(cat_item.inner_h_min)
                    else:
                        fridge_h = 1800.0
                    if raw_fd is not None and float(raw_fd) > 0.0:
                        encl_d = max(700.0, float(raw_fd))
                    else:
                        encl_d = max(700.0, float(seg.base_depth), seg_ceil_d if enable_ceiling_tier else 700.0)
                    encl_carcass_d = encl_d - board_t - door_gap
                    inner_x0 = tall_x0 + board_t
                    inner_x1 = tall_x0 + tall_w - board_t
                    inner_w = max(200.0, inner_x1 - inner_x0)

                    # Cao độ khớp nối 2 khối trên-dưới: khóa bằng đỉnh T1 (upper_z1) để khe móc 25mm thẳng hàng liền mạch
                    has_any_upper = bool(seg_upper) or any(m.tier == "UPPER" for m in spec.modules)
                    joint_z = float(upper_z1) if has_any_upper else 2280.0
                    if joint_z < fridge_h + 220.0:
                        joint_z = min(top_z_limit, fridge_h + 220.0)
                    has_upper_block = (top_z_limit - joint_z) >= 200.0
                    lower_top_z = joint_z if has_upper_block else top_z_limit

                    # 2 hồi phủ khối dưới (sâu 700mm, Z = 0 .. lower_top_z — tách tại joint_z tránh vượt khổ 2440mm)
                    seg_parts.append(
                        _make_box(
                            part_id=f"{seg_prefix}{mod.id}_ENCL_SIDE_L",
                            module_id=mod.id,
                            group="KITCHEN_TALL",
                            role="SIDE_LEFT",
                            material_group=mod.door_material or "MDF_CANH",
                            x=tall_x0,
                            y=0.0,
                            z=0.0,
                            w=board_t,
                            d=encl_d,
                            h=lower_top_z,
                        )
                    )
                    seg_parts.append(
                        _make_box(
                            part_id=f"{seg_prefix}{mod.id}_ENCL_SIDE_R",
                            module_id=mod.id,
                            group="KITCHEN_TALL",
                            role="SIDE_RIGHT",
                            material_group=mod.door_material or "MDF_CANH",
                            x=tall_x0 + tall_w - board_t,
                            y=0.0,
                            z=0.0,
                            w=board_t,
                            d=encl_d,
                            h=lower_top_z,
                        )
                    )

                    # 3 thanh giằng sau 80mm trong hốc tủ lạnh (đáy - giữa - đỉnh hốc, để trống hậu thoáng khí)
                    cleat_80 = 80.0
                    mid_cleat_z = round(max(cleat_80 + 20.0, (fridge_h - cleat_80) * 0.5), 1)
                    top_cleat_z = max(mid_cleat_z + cleat_80 + 20.0, fridge_h - cleat_80)
                    for c_idx, cz in enumerate((0.0, mid_cleat_z, top_cleat_z), start=1):
                        seg_parts.append(
                            _make_box(
                                part_id=f"{seg_prefix}{mod.id}_BACK_CLEAT_80_{c_idx}",
                                module_id=mod.id,
                                group="KITCHEN_TALL",
                                role="WALL_CLEAT",
                                material_group="MDF_THUNG",
                                x=inner_x0,
                                y=0.0,
                                z=cz,
                                w=inner_w,
                                d=board_t,
                                h=cleat_80,
                            )
                        )

                    # Phào nóc chữ U (1 thanh trước bằng mặt hồi + 2 thanh hông trái/phải)
                    if top_filler_h > 0.0:
                        seg_parts.append(
                            _make_box(
                                part_id=f"{seg_prefix}{mod.id}_TOP_FILLER_FRONT",
                                module_id=mod.id,
                                group="KITCHEN_TALL",
                                role="TOP_FILLER",
                                material_group=mod.door_material or "MDF_CANH",
                                x=tall_x0,
                                y=encl_d - board_t,
                                z=top_z_limit,
                                w=tall_w,
                                d=board_t,
                                h=top_filler_h,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                part_id=f"{seg_prefix}{mod.id}_TOP_FILLER_SIDE_L",
                                module_id=mod.id,
                                group="KITCHEN_TALL",
                                role="TOP_FILLER",
                                material_group=mod.door_material or "MDF_CANH",
                                x=tall_x0,
                                y=0.0,
                                z=top_z_limit,
                                w=board_t,
                                d=encl_d - board_t,
                                h=top_filler_h,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                part_id=f"{seg_prefix}{mod.id}_TOP_FILLER_SIDE_R",
                                module_id=mod.id,
                                group="KITCHEN_TALL",
                                role="TOP_FILLER",
                                material_group=mod.door_material or "MDF_CANH",
                                x=tall_x0 + tall_w - board_t,
                                y=0.0,
                                z=top_z_limit,
                                w=board_t,
                                d=encl_d - board_t,
                                h=top_filler_h,
                            )
                        )

                    fridge_cell = Cell(
                        module_id=mod.id,
                        role="FRIDGE",
                        tier="TALL",
                        x0=inner_x0,
                        x1=inner_x1,
                        y0=board_t,
                        y1=encl_d,
                        z0=0.0,
                        z1=fridge_h,
                        module_x0=tall_x0,
                        module_x1=tall_x0 + tall_w,
                        carcass_d=encl_carcass_d,
                        run_z0=0.0,
                        run_z1=fridge_h,
                        material_group="MDF_THUNG",
                        module=mod,
                        catalog_item=cat_item,
                        is_floor_cavity=True,
                        is_separate_carcass=True,
                    )
                    seg_base_cells.append(fridge_cell)
                    if cat_item is not None:
                        audit_items.extend(
                            validate_item_fit(
                                cat_item,
                                inner_w=inner_w,
                                inner_d=max(encl_d, cat_item.inner_d_min),
                                inner_h=fridge_h,
                                counter_height=None,
                                module_id=mod.id,
                            )
                        )
                    # Khối 3D Tủ lạnh Side-by-Side minh họa (layer 9. Phu kien, is_board=False)
                    if spec.overrides.include_3d_appliances:
                        fr_w = max(200.0, inner_w - 60.0)
                        fr_d = max(450.0, encl_carcass_d - 30.0)
                        fr_h = max(1200.0, fridge_h - 35.0)
                        fr_x0 = inner_x0 + (inner_w - fr_w) * 0.5
                        fr_y0 = board_t + 10.0
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_APPL_FRIDGE_BODY", mod.id, "KITCHEN_TALL",
                                "APPLIANCE_FRIDGE", "THIET_BI_TU_LANH",
                                fr_x0, fr_y0, 0.0, fr_w, fr_d - 28.0, fr_h,
                            )
                        )
                        half_fw = (fr_w - 8.0) * 0.5
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_APPL_FRIDGE_DOOR_L", mod.id, "KITCHEN_TALL",
                                "APPLIANCE_FRIDGE", "THIET_BI_TU_LANH",
                                fr_x0 + 2.0, fr_y0 + fr_d - 26.0, 8.0, half_fw, 26.0, fr_h - 16.0,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_APPL_FRIDGE_DOOR_R", mod.id, "KITCHEN_TALL",
                                "APPLIANCE_FRIDGE", "THIET_BI_TU_LANH",
                                fr_x0 + 6.0 + half_fw, fr_y0 + fr_d - 26.0, 8.0, half_fw, 26.0, fr_h - 16.0,
                            )
                        )

                    seg_mep.append(
                        MepPoint(
                            type="DIEN",
                            code="O_CAM_TU_LANH",
                            x=round(tall_x0 + 0.5 * tall_w, 2),
                            y=0.0,
                            elevation_z=450.0,
                            ref_z="FLOOR",
                            label=f"Ổ cắm tủ lạnh ({mod.id})",
                        )
                    )

                    # Khoang giữa trên tủ lạnh (Z = fridge_h .. lower_top_z): đáy + nóc + hậu 8mm + 1 cánh lật ngang (<=550mm)
                    mid_h = lower_top_z - fridge_h
                    if mid_h >= 180.0:
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_MID_BOTTOM", mod.id, "KITCHEN_TALL",
                                "BOTTOM_PANEL", "MDF_THUNG",
                                inner_x0, 0.0, fridge_h, inner_w, encl_carcass_d, board_t,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_MID_TOP", mod.id, "KITCHEN_TALL",
                                "TOP_PANEL", "MDF_THUNG",
                                inner_x0, 0.0, lower_top_z - board_t, inner_w, encl_carcass_d, board_t,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_MID_BACK", mod.id, "KITCHEN_TALL",
                                "BACK_PANEL", "MDF_HAU",
                                inner_x0, back_recess, fridge_h + board_t,
                                inner_w, back_t, max(40.0, mid_h - 2.0 * board_t),
                            )
                        )
                        mid_is_flap = mid_h <= 550.0
                        mid_door_count = 1 if mid_is_flap else (2 if inner_w >= 550.0 else 1)
                        mid_cell = Cell(
                            module_id=f"{mod.id}_MID",
                            role="FRIDGE_MID",
                            tier="UPPER",
                            x0=inner_x0,
                            x1=inner_x1,
                            y0=back_recess + back_t,
                            y1=encl_carcass_d,
                            z0=fridge_h + board_t,
                            z1=lower_top_z - board_t,
                            module_x0=inner_x0,
                            module_x1=inner_x1,
                            carcass_d=encl_carcass_d,
                            run_z0=fridge_h,
                            run_z1=lower_top_z,
                            material_group="MDF_THUNG",
                            door_material=mod.door_material or "MDF_CANH",
                            module=ModuleSpec(
                                id=f"{mod.id}_MID",
                                segment_id=seg.id,
                                tier="UPPER",
                                role="FRIDGE_MID",
                                width=inner_w,
                                door_count=mid_door_count,
                            ),
                        )
                        seg_upper_cells.append(mid_cell)
                        if mid_is_flap:
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_MID_DOOR_FLAP", f"{mod.id}_MID", "KITCHEN_TALL",
                                    "DOOR_WOOD", mod.door_material or "MDF_CANH",
                                    inner_x0 + door_gap * 0.5, encl_carcass_d + door_gap, fridge_h + door_gap * 0.5,
                                    max(80.0, inner_w - door_gap), board_t, max(80.0, mid_h - door_gap),
                                    opening_symbol=OpeningSymbol(swing_dir="UP", hinge_side="TOP", door_count=1),
                                )
                            )
                        else:
                            seg_parts.extend(
                                populator.add_doors(
                                    mid_cell,
                                    count=mid_door_count,
                                    group="KITCHEN_TALL",
                                    beveled_45=False,
                                    audit_items=audit_items,
                                    bottom_overhang=0.0,
                                    add_handles=(populator.kitchen_handle_mode == "HANDLES"),
                                )
                            )

                    # Khối trên cùng (Z = joint_z .. top_z_limit): đặt trực tiếp không đáy riêng + 2 thanh 60mm + 2 cánh mở vát 45°
                    if has_upper_block:
                        up_h = top_z_limit - joint_z
                        seg_parts.append(
                            _make_box(
                                part_id=f"{seg_prefix}{mod.id}_UP_SIDE_L",
                                module_id=f"{mod.id}_OVER",
                                group="KITCHEN_TALL",
                                role="SIDE_LEFT",
                                material_group=mod.door_material or "MDF_CANH",
                                x=tall_x0,
                                y=0.0,
                                z=joint_z,
                                w=board_t,
                                d=encl_d,
                                h=up_h,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                part_id=f"{seg_prefix}{mod.id}_UP_SIDE_R",
                                module_id=f"{mod.id}_OVER",
                                group="KITCHEN_TALL",
                                role="SIDE_RIGHT",
                                material_group=mod.door_material or "MDF_CANH",
                                x=tall_x0 + tall_w - board_t,
                                y=0.0,
                                z=joint_z,
                                w=board_t,
                                d=encl_d,
                                h=up_h,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_OVER_TOP", f"{mod.id}_OVER", "KITCHEN_TALL",
                                "TOP_PANEL", "MDF_THUNG",
                                inner_x0, 0.0, top_z_limit - board_t, inner_w, encl_carcass_d, board_t,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_OVER_BACK", f"{mod.id}_OVER", "KITCHEN_TALL",
                                "BACK_PANEL", "MDF_HAU",
                                inner_x0, back_recess, joint_z,
                                inner_w, back_t, max(40.0, up_h - board_t),
                            )
                        )
                        # 2 thanh khớp nối 60mm (chặn khe trước & giằng sau, vật liệu MDF_THUNG)
                        jh_fr = min(60.0, max(20.0, up_h - board_t - 10.0))
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_OVER_JOINT_BLOCKER_60", f"{mod.id}_OVER", "KITCHEN_TALL",
                                "JOINT_BLOCKER_60", "MDF_THUNG",
                                inner_x0, encl_carcass_d - board_t, joint_z,
                                inner_w, board_t, jh_fr,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_OVER_JOINT_CLEAT_BACK_60", f"{mod.id}_OVER", "KITCHEN_TALL",
                                "WALL_CLEAT", "MDF_THUNG",
                                inner_x0, back_recess + back_t, joint_z,
                                inner_w, board_t, jh_fr,
                            )
                        )
                        over_cell = Cell(
                            module_id=f"{mod.id}_OVER",
                            role="FRIDGE_OVER",
                            tier="TALL_OVER",
                            x0=inner_x0,
                            x1=inner_x1,
                            y0=back_recess + back_t,
                            y1=encl_carcass_d,
                            z0=joint_z,
                            z1=top_z_limit - board_t,
                            module_x0=inner_x0,
                            module_x1=inner_x1,
                            carcass_d=encl_carcass_d,
                            run_z0=joint_z,
                            run_z1=top_z_limit,
                            material_group="MDF_THUNG",
                            door_material=mod.door_material or "MDF_CANH",
                            module=ModuleSpec(
                                id=f"{mod.id}_OVER",
                                segment_id=seg.id,
                                tier="UPPER",
                                role="FRIDGE_OVER",
                                width=inner_w,
                                door_count=2 if inner_w >= 550.0 else 1,
                            ),
                        )
                        seg_upper_cells.append(over_cell)
                        is_hl = populator.kitchen_handle_mode != "HANDLES"
                        seg_parts.extend(
                            populator.add_doors(
                                over_cell,
                                count=2 if inner_w >= 550.0 else 1,
                                group="KITCHEN_TALL",
                                beveled_45=is_hl,
                                audit_items=audit_items,
                                bottom_overhang=0.0,
                                bottom_raise=(finger_gap if is_hl else 0.0),
                                add_handles=(not is_hl),
                                bevel_edge=("BOTTOM" if is_hl else "TOP"),
                            )
                        )
                elif role_u == "TALL_PANTRY":
                    # Tủ đồ khô chuẩn xưởng: tách 2 khối tại đỉnh T1 (upper_z1), 2 hồi phủ MDF_CANH sâu bằng mặt cánh,
                    # cánh lọt phẳng 0mm giữa 2 hồi, khớp nối trên-dưới thanh chặn 60mm không đáy riêng,
                    # cánh dưới chọn Cánh kín hoặc Khung kính 80mm; bên trong chọn 5 khoang (4 đợt) hoặc Phụ kiện 6 tầng.
                    ov_p = mod.module_overrides or {}
                    pantry_d = max(350.0, float(ov_p.get("pantry_depth") or 600.0))
                    pantry_carcass_d = max(250.0, pantry_d - board_t - door_gap)
                    pantry_door_style = str(ov_p.get("pantry_door_style") or "SOLID").strip().upper()
                    pantry_interior = str(ov_p.get("pantry_interior") or "SHELVES_5").strip().upper()
                    p_door_mat = mod.door_material or "MDF_CANH"
                    inner_x0 = tall_x0 + board_t
                    inner_x1 = tall_x0 + tall_w - board_t
                    inner_w = max(120.0, tall_w - 2.0 * board_t)

                    joint_z = (
                        upper_z1
                        if (upper_z1 > base_z1 + 400.0 and (top_z_limit - upper_z1) >= 180.0)
                        else top_z_limit
                    )
                    has_upper_block = (top_z_limit - joint_z) >= 180.0
                    n_p_doors = 2 if tall_w >= 700.0 else 1

                    # --- KHỐI DƯỚI (Z = 0 .. joint_z) ---
                    # 2 hồi phủ MDF_CANH sâu bằng mặt cánh, cắm thẳng sàn Z=0
                    seg_parts.append(
                        _make_box(
                            f"{seg_prefix}{mod.id}_LOW_SIDE_L", mod.id, "KITCHEN_TALL",
                            "SIDE_LEFT", p_door_mat,
                            tall_x0, 0.0, 0.0, board_t, pantry_d, joint_z,
                        )
                    )
                    seg_parts.append(
                        _make_box(
                            f"{seg_prefix}{mod.id}_LOW_SIDE_R", mod.id, "KITCHEN_TALL",
                            "SIDE_RIGHT", p_door_mat,
                            tall_x0 + tall_w - board_t, 0.0, 0.0, board_t, pantry_d, joint_z,
                        )
                    )
                    # Len chân trước (lọt giữa 2 hồi, thụt bằng mặt thùng) + xương chân sau
                    if plinth_h > 0.0:
                        if double_plinth_front:
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_PLINTH_FRONT_INNER", mod.id, "KITCHEN_TALL",
                                    "PLINTH_FRONT", "MDF_THUNG",
                                    inner_x0, pantry_carcass_d - 2.0 * board_t, 0.0, inner_w, board_t, plinth_h,
                                )
                            )
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_PLINTH_FRONT_OUTER", mod.id, "KITCHEN_TALL",
                                    "PLINTH_FRONT", p_door_mat,
                                    inner_x0, pantry_carcass_d - board_t, 0.0, inner_w, board_t, plinth_h,
                                )
                            )
                        else:
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_PLINTH_FRONT", mod.id, "KITCHEN_TALL",
                                    "PLINTH_FRONT", p_door_mat,
                                    inner_x0, pantry_carcass_d - board_t, 0.0, inner_w, board_t, plinth_h,
                                )
                            )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_PLINTH_BACK", mod.id, "KITCHEN_TALL",
                                "PLINTH_BACK", "MDF_THUNG",
                                inner_x0, 0.0, 0.0, inner_w, board_t, plinth_h,
                            )
                        )

                    # Đáy thùng dưới, nóc khối dưới, hậu 8mm soi rãnh
                    seg_parts.append(
                        _make_box(
                            f"{seg_prefix}{mod.id}_LOW_BOTTOM", mod.id, "KITCHEN_TALL",
                            "BOTTOM_PANEL", "MDF_THUNG",
                            inner_x0, 0.0, plinth_h, inner_w, pantry_carcass_d, board_t,
                        )
                    )
                    seg_parts.append(
                        _make_box(
                            f"{seg_prefix}{mod.id}_LOW_TOP", mod.id, "KITCHEN_TALL",
                            "TOP_PANEL", "MDF_THUNG",
                            inner_x0, 0.0, joint_z - board_t, inner_w, pantry_carcass_d, board_t,
                        )
                    )
                    low_inner_z0 = plinth_h + board_t
                    low_inner_z1 = joint_z - board_t
                    seg_parts.append(
                        _make_box(
                            f"{seg_prefix}{mod.id}_LOW_BACK", mod.id, "KITCHEN_TALL",
                            "BACK_PANEL", "MDF_HAU",
                            inner_x0, back_recess, low_inner_z0, inner_w, back_t, max(40.0, low_inner_z1 - low_inner_z0),
                        )
                    )

                    # Bên trong khối dưới: 5 khoang (4 đợt gỗ chia đều) HOẶC Phụ kiện giá đồ khô 6 tầng
                    p_inner_y0 = back_recess + back_t
                    p_shelf_d = max(120.0, pantry_carcass_d - p_inner_y0 - 10.0)
                    if pantry_interior == "PULLOUT_6_TIER":
                        if spec.overrides.include_3d_appliances:
                            rack_w = max(120.0, inner_w - 36.0)
                            rack_d = max(200.0, p_shelf_d - 30.0)
                            rack_x0 = inner_x0 + 0.5 * (inner_w - rack_w)
                            rack_y0 = p_inner_y0 + 15.0
                            rack_h_span = max(300.0, (low_inner_z1 - low_inner_z0) - 80.0)
                            # 2 thanh khung đứng + 6 rổ lưới inox 6 tầng
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_RACK_FRAME_L", mod.id, "KITCHEN_TALL",
                                    "HARDWARE_PANTRY_RACK", "INOX_PHU_KIEN",
                                    rack_x0, rack_y0 + rack_d * 0.45, low_inner_z0 + 30.0, 14.0, 14.0, rack_h_span,
                                )
                            )
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_RACK_FRAME_R", mod.id, "KITCHEN_TALL",
                                    "HARDWARE_PANTRY_RACK", "INOX_PHU_KIEN",
                                    rack_x0 + rack_w - 14.0, rack_y0 + rack_d * 0.45, low_inner_z0 + 30.0, 14.0, 14.0, rack_h_span,
                                )
                            )
                            tier_step = rack_h_span / 6.0
                            for ti in range(6):
                                tz = low_inner_z0 + 40.0 + ti * tier_step
                                seg_parts.append(
                                    _make_box(
                                        f"{seg_prefix}{mod.id}_RACK_BASKET_{ti + 1}", mod.id, "KITCHEN_TALL",
                                        "HARDWARE_PANTRY_RACK", "INOX_PHU_KIEN",
                                        rack_x0 + 16.0, rack_y0, tz, max(80.0, rack_w - 32.0), rack_d, 68.0,
                                    )
                                )
                    else:
                        # Mặc định SHELVES_5: 4 tấm đợt ngang chia đều thành 5 khoang để đồ
                        n_shelves = 4
                        clear_s_h = (low_inner_z1 - low_inner_z0) - n_shelves * board_t
                        bay_h = clear_s_h / (n_shelves + 1)
                        if bay_h >= 60.0:
                            for si in range(n_shelves):
                                sz = low_inner_z0 + (si + 1) * bay_h + si * board_t
                                seg_parts.append(
                                    _make_box(
                                        f"{seg_prefix}{mod.id}_SHELF_{si + 1}", mod.id, "KITCHEN_TALL",
                                        "SHELF", "MDF_THUNG",
                                        inner_x0, p_inner_y0, sz, inner_w, p_shelf_d, board_t,
                                    )
                                )

                    # Cánh khối dưới: cánh lọt phẳng 0mm giữa 2 hồi phủ (SOLID hoặc GLASS_FRAME_80)
                    door_y0 = pantry_carcass_d + door_gap
                    low_door_z0 = plinth_h + door_gap * 0.5
                    low_door_h = max(120.0, (joint_z - door_gap * 0.5) - low_door_z0)
                    leaf_w = max(80.0, (inner_w - (n_p_doors + 1) * door_gap) / n_p_doors)
                    for di in range(n_p_doors):
                        lx0 = inner_x0 + door_gap + di * (leaf_w + door_gap)
                        swing = "LEFT" if (n_p_doors == 1 or di == 0) else "RIGHT"
                        osym = OpeningSymbol(swing_dir=swing, hinge_side=swing, door_count=n_p_doors)
                        if pantry_door_style == "GLASS_FRAME_80":
                            fw_frame = min(80.0, leaf_w * 0.32, low_door_h * 0.25)
                            inner_gw = max(20.0, leaf_w - 2.0 * fw_frame)
                            inner_gh = max(40.0, low_door_h - 2.0 * fw_frame)
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_LOW_DOOR_{di + 1}_FRAME_L", mod.id, "KITCHEN_TALL",
                                    "DOOR_WOOD", p_door_mat,
                                    lx0, door_y0, low_door_z0, fw_frame, board_t, low_door_h,
                                    opening_symbol=osym,
                                )
                            )
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_LOW_DOOR_{di + 1}_FRAME_R", mod.id, "KITCHEN_TALL",
                                    "DOOR_WOOD", p_door_mat,
                                    lx0 + leaf_w - fw_frame, door_y0, low_door_z0, fw_frame, board_t, low_door_h,
                                )
                            )
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_LOW_DOOR_{di + 1}_FRAME_BOT", mod.id, "KITCHEN_TALL",
                                    "DOOR_WOOD", p_door_mat,
                                    lx0 + fw_frame, door_y0, low_door_z0, inner_gw, board_t, fw_frame,
                                )
                            )
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_LOW_DOOR_{di + 1}_FRAME_TOP", mod.id, "KITCHEN_TALL",
                                    "DOOR_WOOD", p_door_mat,
                                    lx0 + fw_frame, door_y0, low_door_z0 + low_door_h - fw_frame, inner_gw, board_t, fw_frame,
                                )
                            )
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_LOW_DOOR_{di + 1}_GLASS", mod.id, "KITCHEN_TALL",
                                    "DOOR_GLASS", "CANH_KINH",
                                    lx0 + fw_frame, door_y0 + (board_t - 5.0) * 0.5, low_door_z0 + fw_frame,
                                    inner_gw, 5.0, inner_gh,
                                )
                            )
                        else:
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_LOW_DOOR_{di + 1}", mod.id, "KITCHEN_TALL",
                                    "DOOR_WOOD", p_door_mat,
                                    lx0, door_y0, low_door_z0, leaf_w, board_t, low_door_h,
                                    opening_symbol=osym,
                                )
                            )
                        if populator.kitchen_handle_mode == "HANDLES":
                            hx = (lx0 + leaf_w - 30.0) if swing == "LEFT" else (lx0 + 18.0)
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_LOW_HANDLE_{di + 1}", mod.id, "KITCHEN_TALL",
                                    "DOOR_HANDLE", "INOX_PHU_KIEN",
                                    hx, door_y0 + board_t, low_door_z0 + low_door_h * 0.45, 12.0, 22.0, 160.0,
                                )
                            )

                    pantry_low_cell = Cell(
                        module_id=mod.id,
                        role="TALL_PANTRY",
                        tier="TALL",
                        x0=inner_x0,
                        x1=inner_x1,
                        y0=p_inner_y0,
                        y1=pantry_carcass_d,
                        z0=low_inner_z0,
                        z1=low_inner_z1,
                        module_x0=tall_x0,
                        module_x1=tall_x0 + tall_w,
                        carcass_d=pantry_carcass_d,
                        run_z0=plinth_h,
                        run_z1=joint_z,
                        material_group="MDF_THUNG",
                        door_material=p_door_mat,
                        module=mod,
                        is_separate_carcass=True,
                    )
                    seg_base_cells.append(pantry_low_cell)

                    # --- KHỐI TRÊN (Z = joint_z .. top_z_limit): đặt trực tiếp không đáy riêng + 2 thanh 60mm + cánh vát 45° nâng 25mm ---
                    if has_upper_block:
                        up_h = top_z_limit - joint_z
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_UP_SIDE_L", f"{mod.id}_OVER", "KITCHEN_TALL",
                                "SIDE_LEFT", p_door_mat,
                                tall_x0, 0.0, joint_z, board_t, pantry_d, up_h,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_UP_SIDE_R", f"{mod.id}_OVER", "KITCHEN_TALL",
                                "SIDE_RIGHT", p_door_mat,
                                tall_x0 + tall_w - board_t, 0.0, joint_z, board_t, pantry_d, up_h,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_UP_TOP", f"{mod.id}_OVER", "KITCHEN_TALL",
                                "TOP_PANEL", "MDF_THUNG",
                                inner_x0, 0.0, top_z_limit - board_t, inner_w, pantry_carcass_d, board_t,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_UP_BACK", f"{mod.id}_OVER", "KITCHEN_TALL",
                                "BACK_PANEL", "MDF_HAU",
                                inner_x0, back_recess, joint_z, inner_w, back_t, max(40.0, up_h - board_t),
                            )
                        )
                        jh_p = min(60.0, max(20.0, up_h - board_t - 10.0))
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_UP_JOINT_BLOCKER_60", f"{mod.id}_OVER", "KITCHEN_TALL",
                                "JOINT_BLOCKER_60", "MDF_THUNG",
                                inner_x0, pantry_carcass_d - board_t, joint_z, inner_w, board_t, jh_p,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_UP_JOINT_CLEAT_BACK_60", f"{mod.id}_OVER", "KITCHEN_TALL",
                                "WALL_CLEAT", "MDF_THUNG",
                                inner_x0, back_recess + back_t, joint_z, inner_w, board_t, jh_p,
                            )
                        )
                        is_hl_p = populator.kitchen_handle_mode != "HANDLES"
                        up_door_z0 = joint_z + (finger_gap if is_hl_p else door_gap * 0.5)
                        up_door_h = max(80.0, (top_z_limit - door_gap * 0.5) - up_door_z0)
                        for di in range(n_p_doors):
                            lx0 = inner_x0 + door_gap + di * (leaf_w + door_gap)
                            swing = "LEFT" if (n_p_doors == 1 or di == 0) else "RIGHT"
                            if is_hl_p:
                                seg_parts.append(
                                    _make_beveled_door_45(
                                        f"{seg_prefix}{mod.id}_UP_DOOR_{di + 1}", f"{mod.id}_OVER", "KITCHEN_TALL",
                                        "DOOR_BEVELED_45", p_door_mat,
                                        lx0, door_y0, up_door_z0, leaf_w, board_t, up_door_h,
                                        opening_symbol=OpeningSymbol(swing_dir=swing, hinge_side=swing, door_count=n_p_doors),
                                        bevel_edge="BOTTOM",
                                    )
                                )
                            else:
                                seg_parts.append(
                                    _make_box(
                                        f"{seg_prefix}{mod.id}_UP_DOOR_{di + 1}", f"{mod.id}_OVER", "KITCHEN_TALL",
                                        "DOOR_WOOD", p_door_mat,
                                        lx0, door_y0, up_door_z0, leaf_w, board_t, up_door_h,
                                        opening_symbol=OpeningSymbol(swing_dir=swing, hinge_side=swing, door_count=n_p_doors),
                                    )
                                )
                            if not is_hl_p:
                                hx = (lx0 + leaf_w - 30.0) if swing == "LEFT" else (lx0 + 18.0)
                                seg_parts.append(
                                    _make_box(
                                        f"{seg_prefix}{mod.id}_UP_HANDLE_{di + 1}", f"{mod.id}_OVER", "KITCHEN_TALL",
                                        "DOOR_HANDLE", "INOX_PHU_KIEN",
                                        hx, door_y0 + board_t, up_door_z0 + 35.0, 12.0, 22.0, 128.0,
                                    )
                                )

                    # Phào nóc chữ U phẳng mặt hồi phủ
                    if top_filler_h > 0.0:
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_TOP_FILLER_FRONT", mod.id, "KITCHEN_TALL",
                                "TOP_FILLER", p_door_mat,
                                tall_x0, pantry_d - board_t, top_z_limit, tall_w, board_t, top_filler_h,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_TOP_FILLER_SIDE_L", mod.id, "KITCHEN_TALL",
                                "TOP_FILLER", p_door_mat,
                                tall_x0, 0.0, top_z_limit, board_t, pantry_d - board_t, top_filler_h,
                            )
                        )
                        seg_parts.append(
                            _make_box(
                                f"{seg_prefix}{mod.id}_TOP_FILLER_SIDE_R", mod.id, "KITCHEN_TALL",
                                "TOP_FILLER", p_door_mat,
                                tall_x0 + tall_w - board_t, 0.0, top_z_limit, board_t, pantry_d - board_t, top_filler_h,
                            )
                        )
                else:
                    # OVEN_TOWER (tháp lò nướng đứng — tùy chọn phụ)
                    tp, tc = _compile_tier(
                        tier_name="TALL",
                        group_name="KITCHEN_TALL",
                        modules=[mod],
                        depth=max(float(seg.base_depth), seg_ceil_d if enable_ceiling_tier else float(seg.base_depth)),
                        z0=base_z0,
                        z1=top_z_limit,
                        cabinet_type="kitchen",
                        use_top_rails=False,
                        plinth_h=plinth_h,
                        plinth_recess=plinth_recess,
                        top_filler_h=top_filler_h,
                        counter_height=None,
                        shell_builder=shell_builder,
                        populator=populator,
                        audit_items=audit_items,
                        base_dir=base_dir,
                        start_x=tall_x0,
                        run_prefix=f"{seg_prefix}{mod.id}_",
                        plinth_flush_to_door=(not plinth_flush_to_carcass),
                        side_to_floor=True,
                        double_plinth_front=double_plinth_front,
                    )
                    seg_parts.extend(tp)
                    seg_base_cells.extend(tc)
                    if role_u == "OVEN_TOWER":
                        seg_mep.append(
                            MepPoint(
                                type="DIEN",
                                code="CB_LO_NUONG_20A",
                                x=round(tall_x0 + 0.5 * tall_w, 2),
                                y=0.0,
                                elevation_z=1100.0,
                                ref_z="FLOOR",
                                label=f"Nguồn lò nướng / vi sóng ({mod.id})",
                            )
                        )
            else:
                if not pending_base:
                    pending_base_x0 = cursor_x
                pending_base.append(mod)
                cursor_x += float(mod.width)

        _flush_pending_base()

        # Mặt đá + Kính ốp cho phạm vi các khoang BASE trên segment này (0 chồng lấn chữ L & không đè tủ cao)
        if base_x_ranges:
            stone_x0 = base_x_ranges[0][0]
            stone_x1 = base_x_ranges[-1][1]
            bs_x0 = stone_x0
            bs_x1 = stone_x1
            if is_l_shape and seg_idx > 0:
                prev_seg = spec.placement.segments[seg_idx - 1]
                # Khít cạnh mặt đá nhánh 1 (y = prev_base_depth + stone_overhang) & kính nhánh 1 (y = 8.0)
                stone_x0 = float(prev_seg.base_depth) + stone_overhang
                bs_x0 = 8.0
            stone_parts, stone_mep = _build_countertop_and_backsplash(
                total_w=float(seg.length),
                base_depth=float(seg.base_depth),
                counter_h=counter_h,
                stone_t=stone_t,
                stone_overhang=stone_overhang,
                backsplash_h=backsplash_h,
                base_cells=[c for c in seg_base_cells if c.tier == "BASE"],
                stone_x0=stone_x0,
                stone_x1=stone_x1,
                backsplash_x0=bs_x0,
                backsplash_x1=bs_x1,
                id_prefix=f"KITCHEN_{seg.id}" if is_l_shape else "KITCHEN",
                stone_apron_h=stone_apron_cfg,
            )
            seg_parts.extend(stone_parts)
            seg_mep.extend(stone_mep)

        # Tủ bếp trên (Tầng 2) + Đèn LED gầm tủ trên (ABF_LED7) + Tủ kịch trần (Tầng 3)
        if seg_upper:
            up, uc = _compile_tier(
                tier_name="UPPER",
                group_name="KITCHEN_UPPER",
                modules=seg_upper,
                depth=float(seg.upper_depth),
                z0=upper_z0,
                z1=upper_z1,
                cabinet_type="kitchen",
                use_top_rails=False,
                plinth_h=0.0,
                plinth_recess=0.0,
                top_filler_h=0.0 if enable_ceiling_tier else top_filler_h,
                counter_height=counter_h,
                shell_builder=shell_builder,
                populator=populator,
                audit_items=audit_items,
                base_dir=base_dir,
                start_x=upper_start_x,
                run_prefix=seg_prefix,
                max_run_length_mm=max_run_len,
                add_wall_cleats=True,
                wall_cleat_h=wall_cleat_h,
            )
            seg_parts.extend(up)
            seg_upper_cells.extend(uc)

            # Thanh đèn LED gầm tủ trên (layer ABF_LED7, is_board=False) — cắt dừng hai bên khoang hút mùi & góc chữ L
            if spec.overrides.include_3d_appliances:
                led_y = max(40.0, float(seg.upper_depth) - board_t - door_gap - 55.0)
                led_spans: List[Tuple[float, float]] = []
                cur_led_x0: Optional[float] = None
                cur_led_x1: float = upper_start_x
                scan_x = upper_start_x
                for um in seg_upper:
                    ux0 = scan_x
                    ux1 = scan_x + float(um.width)
                    scan_x = ux1
                    if str(um.role or "").strip().upper() == "HOOD":
                        if cur_led_x0 is not None and (cur_led_x1 - cur_led_x0) > 80.0:
                            led_spans.append((cur_led_x0, cur_led_x1))
                        cur_led_x0 = None
                    else:
                        if cur_led_x0 is None:
                            cur_led_x0 = ux0
                        cur_led_x1 = ux1
                if cur_led_x0 is not None and (cur_led_x1 - cur_led_x0) > 80.0:
                    led_spans.append((cur_led_x0, cur_led_x1))
                for l_idx, (lx0, lx1) in enumerate(led_spans, start=1):
                    lw = (lx1 - lx0) - 30.0
                    if lw > 60.0:
                        seg_parts.append(
                            _make_box(
                                part_id=f"{seg_prefix}LED_UNDER_UPPER_{l_idx}",
                                module_id=None,
                                group="KITCHEN_UPPER",
                                role="LED_STRIP_UNDER",
                                material_group="LED_GAM_TU",
                                x=lx0 + 15.0,
                                y=led_y,
                                z=upper_z0,
                                w=lw,
                                d=14.0,
                                h=7.0,
                            )
                        )

            # Khối 3: Tủ kịch trần (CEILING tier) thẳng mạch cánh đứng với tủ trên
            if enable_ceiling_tier and (ceiling_z1 - ceiling_z0) >= 200.0:
                upper_end_x = upper_start_x + sum(float(m.width) for m in seg_upper)
                ceil_mods: List[ModuleSpec] = []
                if is_l_shape and seg_idx > 0 and ceiling_start_x > upper_start_x + 1e-3:
                    # Cắt phần góc giao trên SEG_2 để tránh giao cắt với tầng kịch trần SEG_1
                    cur_x = upper_start_x
                    for um in seg_upper:
                        mx0 = cur_x
                        mx1 = cur_x + float(um.width)
                        cur_x = mx1
                        if mx1 <= ceiling_start_x + 1e-3:
                            continue
                        eff_x0 = max(mx0, ceiling_start_x)
                        eff_w = round(mx1 - eff_x0, 2)
                        if eff_w < 180.0 and ceil_mods:
                            ceil_mods[-1].width = round(ceil_mods[-1].width + eff_w, 2)
                            ceil_mods[-1].door_count = 2 if ceil_mods[-1].width >= 550.0 else 1
                        else:
                            ceil_mods.append(
                                ModuleSpec(
                                    id=f"{um.id}_CEIL",
                                    segment_id=seg.id,
                                    tier="UPPER",
                                    role="CEILING_STORAGE",
                                    width=eff_w,
                                    door_count=2 if eff_w >= 550.0 else 1,
                                    door_material=um.door_material,
                                )
                            )
                    # Nếu mảnh đầu tiên quá hẹp (< 180mm) thì gộp vào mảnh tiếp theo
                    if len(ceil_mods) >= 2 and ceil_mods[0].width < 180.0:
                        ceil_mods[1].width = round(ceil_mods[1].width + ceil_mods[0].width, 2)
                        ceil_mods[1].door_count = 2 if ceil_mods[1].width >= 550.0 else 1
                        ceil_mods.pop(0)
                else:
                    for um in seg_upper:
                        ceil_mods.append(
                            ModuleSpec(
                                id=f"{um.id}_CEIL",
                                segment_id=seg.id,
                                tier="UPPER",
                                role="CEILING_STORAGE",
                                width=float(um.width),
                                door_count=um.door_count if um.door_count is not None else (2 if float(um.width) >= 550.0 else 1),
                                door_material=um.door_material,
                            )
                        )

                # Quy tắc Cánh Lật vs Cánh Mở cho khối tủ kho trên cùng (T2):
                # - Chiều cao T2 <= 480mm: ưu tiên gộp cặp khoang nhỏ liền kề (<= 1000mm) thành 1 cánh lật ngang
                # - Chiều cao T2 > 480mm: ưu tiên cánh mở dọc thẳng mạch tủ trên T1
                ceil_h_actual = ceiling_z1 - ceiling_z0
                if ceil_mods and ceil_h_actual <= 480.0:
                    merged_ceil: List[ModuleSpec] = []
                    # Trên SEG_1 chữ L, giữ riêng khoang cuối sát góc để không gộp vào vùng cắt góc L
                    protect_last = is_l_shape and seg_idx == 0
                    idx_c = 0
                    while idx_c < len(ceil_mods):
                        cur_m = ceil_mods[idx_c]
                        can_merge_next = (
                            (idx_c + 1) < len(ceil_mods)
                            and not (protect_last and (idx_c + 1) == len(ceil_mods) - 1)
                            and (float(cur_m.width) + float(ceil_mods[idx_c + 1].width)) <= 1000.0
                        )
                        if can_merge_next:
                            nxt_m = ceil_mods[idx_c + 1]
                            comb_w = round(float(cur_m.width) + float(nxt_m.width), 2)
                            merged_ceil.append(
                                ModuleSpec(
                                    id=f"{cur_m.id}_M",
                                    segment_id=seg.id,
                                    tier="UPPER",
                                    role="CEILING_STORAGE",
                                    width=comb_w,
                                    door_count=1,
                                    door_material=cur_m.door_material,
                                    module_overrides={"ceiling_door_style": "FLIP_UP"},
                                )
                            )
                            idx_c += 2
                        else:
                            cur_m.door_count = 1
                            cur_m.module_overrides = {**(cur_m.module_overrides or {}), "ceiling_door_style": "FLIP_UP"}
                            merged_ceil.append(cur_m)
                            idx_c += 1
                    ceil_mods = merged_ceil

                if ceil_mods and (upper_end_x - ceiling_start_x) >= 200.0:
                    # Khi T2 nhô sâu hơn T1 (vd 600mm vs 350mm): cánh T2 phủ hết xuống bằng đáy thùng T2 (bottom_raise=0),
                    # bỏ thanh chặn khe 60mm mặt trước (chỉ giữ tấm đáy kín che gầm nhô) — chuẩn SX Bep aNguyen
                    if not same_uc_depth_seg:
                        for cm in ceil_mods:
                            cm.module_overrides = {**(cm.module_overrides or {}), "ceiling_flush_bottom": True}
                    cp, cc = _compile_tier(
                        tier_name="CEILING",
                        group_name="KITCHEN_CEILING",
                        modules=ceil_mods,
                        depth=seg_ceil_d,
                        z0=ceiling_z0,
                        z1=ceiling_z1,
                        cabinet_type="kitchen",
                        use_top_rails=False,
                        plinth_h=0.0,
                        plinth_recess=0.0,
                        top_filler_h=top_filler_h,
                        counter_height=None,
                        shell_builder=shell_builder,
                        populator=populator,
                        audit_items=audit_items,
                        base_dir=base_dir,
                        start_x=ceiling_start_x,
                        run_prefix=f"{seg_prefix}CEIL_",
                        max_run_length_mm=max_run_len,
                        add_wall_cleats=True,
                        wall_cleat_h=wall_cleat_h,
                        omit_bottom_with_60mm_rails=same_uc_depth_seg,
                        add_front_joint_blocker_60=False,
                    )
                    seg_parts.extend(cp)
                    seg_upper_cells.extend(cc)
            for ucell in uc:
                if ucell.role == "HOOD":
                    seg_mep.append(
                        MepPoint(
                            type="DIEN",
                            code="O_CAM_HUT_MUI",
                            x=round(ucell.center_x, 2),
                            y=0.0,
                            elevation_z=round(upper_z0 + 250.0, 2),
                            ref_z="FLOOR",
                            label=f"Ổ cắm máy hút mùi ({ucell.module_id})",
                        )
                    )

        # Góc giao chữ L tủ trên T1 & Tầng kịch trần T2 không nẹp góc (cf_upper == 0):
        # Cánh SEG_1 kéo rộng sát mặt cánh SEG_2 đúng khe mở 2.0mm, phào trần khít vuông 90°
        if is_l_shape and seg_idx == 0 and cf_upper <= 1e-3:
            next_seg = spec.placement.segments[1]
            next_ceil_d = (
                float(raw_ceil_d)
                if (raw_ceil_d is not None and float(raw_ceil_d) > 0.0)
                else float(params.get("upper_t2_depth", next_seg.base_depth))
            )
            _apply_upper_l_corner_flush_join(
                seg_parts,
                seg_length=float(seg.length),
                upper_blind_d=float(next_seg.upper_depth),
                ceiling_blind_d=next_ceil_d,
                upper_carcass_d=float(seg.upper_depth) - board_t - door_gap,
                ceiling_carcass_d=seg_ceil_d - board_t - door_gap,
                board_t=board_t,
                door_gap=door_gap,
                corner_clearance_mm=2.0,
                seg_prefix=seg_prefix,
            )
        elif is_l_shape and seg_idx > 0 and cf_upper <= 1e-3:
            # Chuẩn SX Bep aNguyen: thùng SEG_2 áp sát mặt thùng SEG_1 (start_x = prev_d - board_t - door_gap),
            # còn cánh đầu sát góc của SEG_2 dừng cách mặt trước cánh SEG_1 đúng 2.0mm (0 va chạm),
            # và phào trần trước TOP_FILLER_FRONT của SEG_2 bắt đầu từ prev_d để chạm khít vuông 90° phào SEG_1.
            for grp_name, prev_d_ref in (("KITCHEN_UPPER", prev_upper_d_ref), ("KITCHEN_CEILING", prev_ceil_d_ref)):
                grp_doors_s2 = [
                    p for p in seg_parts
                    if p.group == grp_name and p.role in ("DOOR_WOOD", "DOOR_BEVELED_45")
                ]
                if grp_doors_s2:
                    leftmost_d = min(grp_doors_s2, key=lambda item: item.origin.x)
                    target_x0 = round(prev_d_ref + 2.0, 2)
                    cur_x0 = float(leftmost_d.origin.x)
                    cur_x1 = cur_x0 + float(leftmost_d.size.w)
                    new_w = round(cur_x1 - target_x0, 2)
                    if abs(cur_x0 - target_x0) > 0.05 and new_w >= 80.0:
                        leftmost_d.origin.x = target_x0
                        leftmost_d.size.w = new_w
                        if leftmost_d.geom_type == "EXTRUDED_POLY" and leftmost_d.thickness is not None:
                            leftmost_d.thickness = new_w
                # Cắt gọn đầu trái phào trần trước TOP_FILLER_FRONT tại đúng prev_d_ref (chạm khít 90° phào SEG_1)
                for pf in seg_parts:
                    if pf.group != grp_name or pf.role != "TOP_FILLER" or pf.geom_type != "BOX":
                        continue
                    if "_TOP_FILLER_FRONT" in pf.id:
                        pfx0 = float(pf.origin.x)
                        pfx1 = pfx0 + float(pf.size.w)
                        if pfx0 < prev_d_ref - 0.1 and pfx1 > prev_d_ref + 20.0:
                            pf.origin.x = round(prev_d_ref, 2)
                            pf.size.w = round(pfx1 - prev_d_ref, 2)

        # Hồi phủ ngoài cùng nguyên tấm (MDF_CANH, sâu bằng mặt cánh, dừng đúng đáy thùng upper_z0 = đỉnh kính ốp)
        u_overhang = 0.0
        if not is_l_shape:
            exposed_ends = ["LEFT", "RIGHT"]
        elif seg_idx == 0:
            # SEG_1 luôn có đầu tự do ở x=0 (LEFT) và đầu giao góc ở x=L1 (RIGHT) cho cả L-RIGHT lẫn L-LEFT
            exposed_ends = ["LEFT"]
        else:
            exposed_ends = ["RIGHT"]

        base_exposed_ends = list(exposed_ends)
        # Nếu có tấm hồi đỡ đá cạnh máy rửa bát (sát hồi tủ lạnh), luôn phủ sâu bằng mặt cánh (MDF_CANH)
        if "LEFT" not in base_exposed_ends and any(
            p.group == "KITCHEN_BASE" and p.id.endswith("_END_SUPPORT_L") for p in seg_parts
        ):
            base_exposed_ends.append("LEFT")

        _apply_flush_outer_end_panels(
            seg_parts,
            groups=["KITCHEN_BASE"],
            end_sides=base_exposed_ends,
            board_t=board_t,
            door_gap=door_gap,
            z_bottom_override=0.0,
            z_top_override=base_z1,
        )
        same_uc_depth = enable_ceiling_tier and abs(
            float(raw_ceil_d if raw_ceil_d is not None else seg.base_depth) - float(seg.upper_depth)
        ) <= 2.0
        if same_uc_depth:
            _apply_flush_outer_end_panels(
                seg_parts,
                groups=["KITCHEN_UPPER", "KITCHEN_CEILING"],
                end_sides=exposed_ends,
                board_t=board_t,
                door_gap=door_gap,
                z_bottom_override=upper_z0 - u_overhang,
                z_top_override=ceiling_h,
            )
        else:
            _apply_flush_outer_end_panels(
                seg_parts,
                groups=["KITCHEN_UPPER"],
                end_sides=exposed_ends,
                board_t=board_t,
                door_gap=door_gap,
                z_bottom_override=upper_z0 - u_overhang,
                z_top_override=upper_z1 if enable_ceiling_tier else ceiling_h,
            )
            if enable_ceiling_tier:
                _apply_flush_outer_end_panels(
                    seg_parts,
                    groups=["KITCHEN_CEILING"],
                    end_sides=exposed_ends,
                    board_t=board_t,
                    door_gap=door_gap,
                    z_bottom_override=ceiling_z0,
                    z_top_override=ceiling_h,
                )

        # Biến đổi tọa độ sang World cho nhánh xoay (seg_idx > 0 hoặc polyline không ở gốc 0)
        if abs(seg_rot) > 1e-6 or abs(p0[0]) > 1e-6 or abs(p0[1]) > 1e-6:
            for pt in seg_parts:
                _transform_part_to_segment(pt, p0, seg_rot)
            for mp in seg_mep:
                wx, wy = _transform_point_to_segment(mp.x, mp.y, p0, seg_rot)
                mp.x = wx
                mp.y = wy

        parts.extend(seg_parts)
        mep_points.extend(seg_mep)

        for c in seg_base_cells + seg_upper_cells:
            elevation_cells.append(
                {
                    "module_id": c.module_id,
                    "segment_id": seg.id,
                    "tier": c.tier,
                    "role": c.role,
                    "x0": round(c.module_x0, 2),
                    "x1": round(c.module_x1, 2),
                    "center_x": round(c.center_x, 2),
                    "inner_w": round(c.inner_w, 2),
                    "hardware_code": c.module.hardware_code if c.module else None,
                }
            )

