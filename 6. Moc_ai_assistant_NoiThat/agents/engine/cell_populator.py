"""LỚP 3: CellPopulator — 6 khối nội thất dùng chung (Shelf, DrawerBank, Door, Rod, Empty, CatalogItem)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from agents.catalog_loader import CatalogItem, get_item_by_code, validate_item_fit
from agents.config_loader import resolve_module_params
from agents.engine.core import (
    Cell,
    _make_beveled_door_45,
    _make_box,
)
from agents.schemas import (
    AuditItem,
    ModuleSpec,
    OpeningSymbol,
    PartIR,
)


class CellPopulator:
    """Sinh hình học nội thất bên trong phạm vi 1 `Cell`: Shelf, DrawerBank, Door, Rod, Empty, CatalogItem."""

    def __init__(
        self,
        board_t: float = 17.0,
        back_t: float = 8.0,
        door_gap: float = 2.0,
        finger_gap: float = 25.0,
        base_door_top_drop: Optional[float] = None,
        door_stop: float = 60.0,
        anti_warp_h: float = 2000.0,
        kitchen_handle_mode: str = "HANDLELESS",
        include_3d_appliances: bool = True,
        wardrobe_door_style: str = "WOOD_HINGED",
        wardrobe_led_mode: str = "HORIZONTAL",
        wardrobe_lower_handle_mode: str = "HANDLE",
        wardrobe_upper_door_style: str = "BEVELED_45",
        wardrobe_upper_door_mode: str = "AUTO",
        wardrobe_door_type: str = "HINGED",
        wardrobe_end_shelf_levels: int = 5,
    ) -> None:
        self.board_t = float(board_t)
        self.back_t = float(back_t)
        self.door_gap = float(door_gap)
        self.finger_gap = float(finger_gap)
        self.base_door_top_drop = (
            float(base_door_top_drop) if base_door_top_drop is not None else float(finger_gap)
        )
        self.door_stop = float(door_stop)
        self.anti_warp_h = float(anti_warp_h)
        self.kitchen_handle_mode = str(kitchen_handle_mode or "HANDLELESS").strip().upper()
        self.include_3d_appliances = bool(include_3d_appliances)
        self.wardrobe_door_style = str(wardrobe_door_style or "WOOD_HINGED").strip().upper()
        self.wardrobe_led_mode = str(wardrobe_led_mode or "HORIZONTAL").strip().upper()
        self.wardrobe_lower_handle_mode = str(wardrobe_lower_handle_mode or "HANDLE").strip().upper()
        self.wardrobe_upper_door_style = str(wardrobe_upper_door_style or "BEVELED_45").strip().upper()
        self.wardrobe_upper_door_mode = str(wardrobe_upper_door_mode or "AUTO").strip().upper()
        self.wardrobe_door_type = str(wardrobe_door_type or "HINGED").strip().upper()
        self.wardrobe_end_shelf_levels = max(3, min(7, int(wardrobe_end_shelf_levels or 5)))

    def add_shelves(self, cell: Cell, count: int, group: str, z_min: Optional[float] = None) -> List[PartIR]:
        if count <= 0 or cell.inner_w <= 20.0:
            return []
        t = self.board_t
        z_start = z_min if z_min is not None else cell.z0
        avail_h = cell.z1 - z_start
        if avail_h <= count * t + 40.0:
            return []
        step = avail_h / (count + 1)
        shelf_d = max(cell.inner_d - 10.0, 40.0)
        parts: List[PartIR] = []
        for idx in range(count):
            sz = z_start + step * (idx + 1) - 0.5 * t
            parts.append(
                _make_box(
                    part_id=f"{cell.module_id}_SHELF_{idx + 1}",
                    module_id=cell.module_id,
                    group=group,
                    role="SHELF",
                    material_group=cell.material_group,
                    x=cell.x0,
                    y=cell.y0,
                    z=sz,
                    w=cell.inner_w,
                    d=shelf_d,
                    h=t,
                )
            )
        return parts

    def add_drawer_bank(
        self,
        cell: Cell,
        count: int,
        group: str,
        outer_fronts: bool = True,
        z_top_limit: Optional[float] = None,
        add_hinge_spacer: bool = False,
        beveled_45_front: bool = False,
        add_handles: bool = False,
        top_finger_gap: float = 0.0,
    ) -> Tuple[List[PartIR], float]:
        """Sinh cụm `count` ngăn kéo chuẩn xưởng (đáy 8mm lọt giữa 4 thành 17mm — 0 giao cắt)."""
        if count <= 0:
            return [], cell.z0
        t = self.board_t
        bt = self.back_t
        parts: List[PartIR] = []

        # Cụm hộp chữ L chuẩn xưởng (sx T2 aTruong) khi là ngăn kéo âm trong tủ áo cánh mở/kính:
        # - Mặt nẹp đứng che bản lề 70mm + vách hồi phụ bắt ray bi chạy kịch hậu + mặt ngăn kéo thụt 90mm
        # - Ngăn kéo ngoài (outer_fronts=True): KHÔNG sinh nẹp che bản lề
        top_z = z_top_limit if z_top_limit is not None else cell.z1
        spacer_h = min(max(40.0, top_z - cell.z0), cell.inner_h)
        use_l_box = (not outer_fronts) and add_hinge_spacer and cell.inner_w > 240.0
        spacer_w = 70.0
        front_recess = 90.0
        y_face = max(cell.y0 + 180.0, cell.carcass_d - front_recess)

        left_inset = 13.0
        right_inset = 13.0
        if use_l_box:
            # 1) Mặt nẹp đứng che bản lề 2 bên (rộng 70mm, dày 17mm, đặt tại y_face)
            parts.append(
                _make_box(
                    part_id=f"{cell.module_id}_HINGE_SPACER_L",
                    module_id=cell.module_id,
                    group=group,
                    role="DRAWER_HINGE_SPACER",
                    material_group=cell.material_group,
                    x=cell.x0,
                    y=y_face,
                    z=cell.z0,
                    w=spacer_w,
                    d=t,
                    h=spacer_h,
                )
            )
            parts.append(
                _make_box(
                    part_id=f"{cell.module_id}_HINGE_SPACER_R",
                    module_id=cell.module_id,
                    group=group,
                    role="DRAWER_HINGE_SPACER",
                    material_group=cell.material_group,
                    x=cell.x1 - spacer_w,
                    y=y_face,
                    z=cell.z0,
                    w=spacer_w,
                    d=t,
                    h=spacer_h,
                )
            )
            # 2) Vách hồi phụ bắt ray bi chạy kịch hậu (từ cell.y0 tới y_face)
            sub_d = max(40.0, y_face - cell.y0)
            parts.append(
                _make_box(
                    part_id=f"{cell.module_id}_DRAWER_SUBSIDE_L",
                    module_id=cell.module_id,
                    group=group,
                    role="DRAWER_SUBSIDE",
                    material_group=cell.material_group,
                    x=cell.x0 + spacer_w - t,
                    y=cell.y0,
                    z=cell.z0,
                    w=t,
                    d=sub_d,
                    h=spacer_h,
                )
            )
            parts.append(
                _make_box(
                    part_id=f"{cell.module_id}_DRAWER_SUBSIDE_R",
                    module_id=cell.module_id,
                    group=group,
                    role="DRAWER_SUBSIDE",
                    material_group=cell.material_group,
                    x=cell.x1 - spacer_w,
                    y=cell.y0,
                    z=cell.z0,
                    w=t,
                    d=sub_d,
                    h=spacer_h,
                )
            )
            left_inset = spacer_w + 13.0
            right_inset = spacer_w + 13.0
            clear_x0 = cell.x0 + spacer_w
            clear_x1 = cell.x1 - spacer_w
        else:
            clear_x0 = cell.x0
            clear_x1 = cell.x1

        bx0 = cell.x0 + left_inset
        bx1 = cell.x1 - right_inset
        bw = bx1 - bx0
        if bw <= 2.0 * t + 20.0:
            return parts, cell.z0

        by0 = cell.y0 + 10.0
        by1 = (y_face - t - 2.0) if use_l_box else (cell.y1 - (15.0 if outer_fronts else 35.0))
        bd = by1 - by0
        if bd <= 2.0 * t + 20.0:
            return parts, cell.z0

        avail_h = top_z - cell.z0
        slot_h = avail_h / count
        box_h = min(max(slot_h - self.finger_gap - 10.0, 90.0), 165.0)

        # Ngăn kéo âm trong khoang rộng >= 800mm: tự chia đôi 2 cột x N tầng (VD 2x2 = 4 hộc)
        # vẫn giữ cặp hộp chữ L che bản lề 70mm 2 bên + thêm vách đứng chia giữa 17mm
        split_2col = (not outer_fronts) and (cell.module_w >= 800.0) and (bw >= 420.0)
        if split_2col:
            mid_x = bx0 + 0.5 * (bw - t)
            div_y0 = cell.y0 if use_l_box else by0
            div_d = (y_face - div_y0) if use_l_box else bd
            parts.append(
                _make_box(
                    f"{cell.module_id}_DRW_MID_DIVIDER",
                    cell.module_id,
                    group,
                    "DIVIDER",
                    cell.material_group,
                    mid_x,
                    div_y0,
                    cell.z0,
                    t,
                    div_d,
                    max(40.0, top_z - cell.z0),
                )
            )
            col_ranges: List[Tuple[str, float, float, float, float]] = [
                ("L", bx0, mid_x - 13.0, clear_x0, mid_x),
                ("R", mid_x + t + 13.0, bx1, mid_x + t, clear_x1),
            ]
        else:
            col_ranges = [("", bx0, bx1, clear_x0, clear_x1)]

        # Thanh chặn khe móc trên cùng 50mm cho mỗi cột ngăn kéo âm (chuẩn sx T2 aTruong __127)
        if use_l_box and avail_h >= 120.0:
            stop_h = 50.0
            for col_tag, _, _, col_cl0, col_cl1 in col_ranges:
                sw_col = col_cl1 - col_cl0
                if sw_col >= 40.0:
                    suf = f"_{col_tag}" if col_tag else ""
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_DRW_TOP_STOP_50{suf}",
                            cell.module_id,
                            group,
                            "DRAWER_FACE_STOP",
                            cell.material_group,
                            col_cl0,
                            y_face - t,
                            top_z - stop_h,
                            sw_col,
                            t,
                            stop_h,
                        )
                    )

        for idx in range(count):
            bz0 = cell.z0 + idx * slot_h + 10.0
            if bz0 + box_h > top_z - 5.0:
                box_h = max(60.0, top_z - 5.0 - bz0)

            for col_tag, cx0, cx1, col_cl0, col_cl1 in col_ranges:
                cw = cx1 - cx0
                if cw <= 2.0 * t + 20.0:
                    continue
                suffix = f"_{col_tag}" if col_tag else ""
                prefix = f"{cell.module_id}_DRW_{idx + 1}{suffix}"
                # 4 thành ngăn kéo 17mm + đáy 8mm lọt giữa (0 giao cắt)
                parts.append(
                    _make_box(
                        f"{prefix}_SIDE_L", cell.module_id, group, "DRAWER_SIDE_L",
                        cell.material_group, cx0, by0, bz0, t, bd, box_h,
                    )
                )
                parts.append(
                    _make_box(
                        f"{prefix}_SIDE_R", cell.module_id, group, "DRAWER_SIDE_R",
                        cell.material_group, cx1 - t, by0, bz0, t, bd, box_h,
                    )
                )
                parts.append(
                    _make_box(
                        f"{prefix}_BACK", cell.module_id, group, "DRAWER_BACK",
                        cell.material_group, cx0 + t, by0, bz0, cw - 2.0 * t, t, box_h,
                    )
                )
                parts.append(
                    _make_box(
                        f"{prefix}_SUBFRONT", cell.module_id, group, "DRAWER_SUBFRONT",
                        cell.material_group, cx0 + t, by1 - t, bz0, cw - 2.0 * t, t, box_h,
                    )
                )
                parts.append(
                    _make_box(
                        f"{prefix}_BOTTOM", cell.module_id, group, "DRAWER_BOTTOM",
                        "MDF_HAU", cx0 + t, by0 + t, bz0, cw - 2.0 * t, bd - 2.0 * t, bt,
                    )
                )
                # Mặt ngăn kéo âm đặt tại y_face (lọt giữa 2 nẹp 70mm, khe 2.5mm, khe móc trên 26mm)
                if use_l_box:
                    fg_gap = self.door_gap
                    ifw = (col_cl1 - col_cl0) - 2.0 * fg_gap
                    ifh = max(60.0, slot_h - self.finger_gap - fg_gap)
                    ifz = cell.z0 + idx * slot_h + fg_gap
                    if ifw >= 40.0 and ifz + ifh <= top_z - 1.0:
                        parts.append(
                            _make_box(
                                f"{prefix}_INNER_FRONT",
                                cell.module_id,
                                group,
                                "INNER_DRAWER_BOX",
                                cell.material_group,
                                col_cl0 + fg_gap,
                                y_face,
                                ifz,
                                ifw,
                                t,
                                ifh,
                                opening_symbol=OpeningSymbol(swing_dir="DRAWER", hinge_side="NONE", drawer_count=1),
                            )
                        )

            prefix = f"{cell.module_id}_DRW_{idx + 1}"

            if outer_fronts:
                # Mặt ngăn kéo ngoài thay cánh cửa (nếu có z_top_limit thì chỉ chiếm từ run_z0 lên z_top_limit)
                gap = self.door_gap
                top_clear = max(gap, float(top_finger_gap)) if top_finger_gap > 0.0 else gap
                between_fg = max(gap, self.finger_gap) if beveled_45_front else gap
                front_top = min(cell.run_z1, float(z_top_limit)) if z_top_limit is not None else cell.run_z1
                run_h = front_top - cell.run_z0
                # Chừa khoảng hạ đỉnh (lợi đá + khe móc) ở trên cùng và khe móc giữa các tầng ngăn kéo
                front_slot = (run_h - gap - top_clear - (count - 1) * between_fg) / count
                fz0 = cell.run_z0 + gap + idx * (front_slot + between_fg)
                fx0 = cell.module_x0 + 0.5 * gap
                fw = cell.module_w - gap
                fy0 = cell.carcass_d + gap
                if beveled_45_front:
                    parts.append(
                        _make_beveled_door_45(
                            part_id=f"{prefix}_FRONT",
                            module_id=cell.module_id,
                            group=group,
                            role="OUTER_DRAWER_BOX",
                            material_group=cell.door_material,
                            x=fx0,
                            y=fy0,
                            z=fz0,
                            w=fw,
                            t=t,
                            h=front_slot,
                            opening_symbol=OpeningSymbol(
                                swing_dir="DRAWER", hinge_side="NONE", drawer_count=1
                            ),
                        )
                    )
                else:
                    parts.append(
                        _make_box(
                            f"{prefix}_FRONT",
                            cell.module_id,
                            group,
                            "OUTER_DRAWER_BOX",
                            cell.door_material,
                            fx0,
                            fy0,
                            fz0,
                            fw,
                            t,
                            front_slot,
                            opening_symbol=OpeningSymbol(
                                swing_dir="DRAWER", hinge_side="NONE", drawer_count=1
                            ),
                        )
                    )
                if add_handles:
                    handle_w = min(160.0, fw * 0.4)
                    parts.append(
                        _make_box(
                            f"{prefix}_HANDLE",
                            cell.module_id,
                            group,
                            "DOOR_HANDLE",
                            "INOX_PHU_KIEN",
                            fx0 + 0.5 * (fw - handle_w),
                            fy0 + t,
                            fz0 + front_slot - 35.0,
                            handle_w,
                            20.0,
                            12.0,
                        )
                    )

            # Nẹp/chặn khe giữa các mặt ngăn kéo vát cạnh (chuẩn Bep aNhat: cao 60mm, mặt trước bằng mặt thùng)
            if outer_fronts and beveled_45_front and idx < count - 1:
                gap = self.door_gap
                top_clear = max(gap, float(top_finger_gap)) if top_finger_gap > 0.0 else gap
                between_fg = max(gap, self.finger_gap)
                front_top = min(cell.run_z1, float(z_top_limit)) if z_top_limit is not None else cell.run_z1
                run_h = front_top - cell.run_z0
                front_slot = (run_h - gap - top_clear - (count - 1) * between_fg) / count
                fz0 = cell.run_z0 + gap + idx * (front_slot + between_fg)
                mid_z = fz0 + front_slot + 0.5 * between_fg
                mid_h = 60.0
                next_bz0 = cell.z0 + (idx + 1) * slot_h + 10.0
                sz0 = max(mid_z - 0.5 * mid_h, bz0 + box_h + 1.0)
                sz1 = min(mid_z + 0.5 * mid_h, next_bz0 - 1.0)
                if sz1 - sz0 >= 15.0:
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_FINGER_STOP_MID_{idx + 1}",
                            module_id=cell.module_id,
                            group=group,
                            role="FINGER_STOP_MID",
                            material_group=cell.material_group,
                            x=cell.x0,
                            y=cell.carcass_d - t,
                            z=sz0,
                            w=cell.inner_w,
                            d=t,
                            h=sz1 - sz0,
                        )
                    )

        # Đợt che đỉnh cụm ngăn kéo âm (chuẩn sx T2 aTruong __128: thụt mặt trước 80mm tránh bản lề)
        used_top_z = top_z
        if not outer_fronts and top_z + t < cell.z1 - 40.0:
            top_shelf_d = (
                max(40.0, cell.carcass_d - 80.0 - cell.y0)
                if use_l_box
                else max(cell.inner_d - 10.0, 40.0)
            )
            parts.append(
                _make_box(
                    part_id=f"{cell.module_id}_DRW_TOP_SHELF",
                    module_id=cell.module_id,
                    group=group,
                    role="SHELF",
                    material_group=cell.material_group,
                    x=cell.x0,
                    y=cell.y0,
                    z=top_z,
                    w=cell.inner_w,
                    d=top_shelf_d,
                    h=t,
                )
            )
            used_top_z = top_z + t

        return parts, used_top_z

    def add_doors(
        self,
        cell: Cell,
        count: int,
        group: str,
        beveled_45: bool = False,
        audit_items: Optional[List[AuditItem]] = None,
        bottom_overhang: float = 0.0,
        bottom_raise: float = 0.0,
        add_handles: Optional[bool] = None,
        bevel_edge: str = "TOP",
        top_finger_gap: float = 0.0,
        flush_bottom: bool = False,
    ) -> List[PartIR]:
        if count <= 0:
            return []
        t = self.board_t
        gap = self.door_gap
        use_handles = (not beveled_45) if add_handles is None else bool(add_handles)
        door_role = "DOOR_BEVELED_45" if beveled_45 else "DOOR_WOOD"
        total_w = cell.module_w - (count + 1) * gap
        if total_w <= 20.0:
            return []
        single_w = total_w / count
        if bottom_raise > 0.0:
            dz0 = (cell.run_z0 - float(bottom_overhang)) + float(bottom_raise)
            door_h = (cell.run_z1 - gap) - dz0
        elif bottom_overhang > 0.0:
            dz0 = cell.run_z0 - float(bottom_overhang)
            door_h = (cell.run_z1 - gap) - dz0
        else:
            top_clear = max(gap, float(top_finger_gap)) if top_finger_gap > 0.0 else gap
            dz0 = cell.run_z0 if flush_bottom else (cell.run_z0 + gap)
            door_h = (cell.run_z1 - top_clear) - dz0
        dy0 = cell.carcass_d + gap

        parts: List[PartIR] = []
        for idx in range(count):
            dx0 = cell.module_x0 + gap + idx * (single_w + gap)
            if count == 1:
                swing = "LEFT"
                hinge = "LEFT"
            else:
                swing = "LEFT" if idx == 0 else "RIGHT"
                hinge = "LEFT" if idx == 0 else "RIGHT"

            if beveled_45 and bottom_overhang <= 0.0:
                parts.append(
                    _make_beveled_door_45(
                        part_id=f"{cell.module_id}_DOOR_{idx + 1}",
                        module_id=cell.module_id,
                        group=group,
                        role=door_role,
                        material_group=cell.door_material,
                        x=dx0,
                        y=dy0,
                        z=dz0,
                        w=single_w,
                        t=t,
                        h=door_h,
                        opening_symbol=OpeningSymbol(
                            swing_dir=swing, hinge_side=hinge, door_count=1
                        ),
                        bevel_edge=bevel_edge,
                    )
                )
            else:
                parts.append(
                    _make_box(
                        part_id=f"{cell.module_id}_DOOR_{idx + 1}",
                        module_id=cell.module_id,
                        group=group,
                        role=door_role,
                        material_group=cell.door_material,
                        x=dx0,
                        y=dy0,
                        z=dz0,
                        w=single_w,
                        d=t,
                        h=door_h,
                        opening_symbol=OpeningSymbol(
                            swing_dir=swing, hinge_side=hinge, door_count=1
                        ),
                    )
                )
            if use_handles:
                hx = (dx0 + single_w - 35.0) if hinge == "LEFT" else (dx0 + 23.0)
                hz = dz0 + (door_h * 0.5 if door_h > 1200.0 else (door_h - 140.0 if cell.tier == "BASE" else 40.0))
                parts.append(
                    _make_box(
                        part_id=f"{cell.module_id}_HANDLE_{idx + 1}",
                        module_id=cell.module_id,
                        group=group,
                        role="DOOR_HANDLE",
                        material_group="INOX_PHU_KIEN",
                        x=hx,
                        y=dy0 + t,
                        z=max(dz0 + 20.0, min(hz, dz0 + door_h - 140.0)),
                        w=12.0,
                        d=22.0,
                        h=min(120.0, max(40.0, door_h * 0.25)),
                    )
                )

        if audit_items is not None and door_h > self.anti_warp_h:
            audit_items.append(
                AuditItem(
                    code=f"ANTI_WARP_2000:{cell.module_id}",
                    level="WARN",
                    module_id=cell.module_id,
                    message=(
                        f"Cánh khoang {cell.module_id} cao {door_h:.1f}mm > {self.anti_warp_h:.0f}mm "
                        "— tự động bổ sung thanh chống cong cánh (ANTI_WARP_2000) vào BOM."
                    ),
                )
            )
        return parts

    def add_glass_doors(
        self,
        cell: Cell,
        count: int,
        group: str,
        style: str = "GLASS_ALUMINUM_20",
        audit_items: Optional[List[AuditItem]] = None,
        bottom_raise: float = 0.0,
    ) -> List[PartIR]:
        """Sinh cánh kính Tủ Áo (chuẩn DC_01/DC_07 & Tang 4 aTruong):
        - GLASS_ALUMINUM_20 (mặc định): 4 thanh khung nhôm mảnh 21x20mm (NHOM_KHUNG) + kính 5mm (CANH_KINH).
        - GLASS_FRAME_80 (tùy chọn): 4 thanh khung gỗ MDF 80mm (MDF_CANH) + kính 5mm (CANH_KINH).
        """
        if count <= 0:
            return []
        t = self.board_t
        gap = self.door_gap
        # Lọt gọn trong hồi phủ ngoài cùng (SIDE_LEFT/SIDE_RIGHT dày t=17mm) nếu khoang nằm ở đầu/cuối dải
        # (vách ngăn chung DIVIDER chỉ chiếm nửa ván 8.5mm < t - 0.5) -> khung nhôm giữ nguyên 21mm, không đâm hồi phủ
        is_left_end = (cell.x0 - cell.module_x0) >= (t - 0.5)
        is_right_end = (cell.module_x1 - cell.x1) >= (t - 0.5)
        span_x0 = (cell.x0 + gap) if is_left_end else (cell.module_x0 + 0.5 * gap)
        span_x1 = (cell.x1 - gap) if is_right_end else (cell.module_x1 - 0.5 * gap)
        total_w = (span_x1 - span_x0) - (count - 1) * gap
        if total_w <= 60.0:
            return []
        single_w = total_w / count
        dz0 = cell.run_z0 + gap + max(0.0, float(bottom_raise))
        door_h = (cell.run_z1 - gap) - dz0
        if door_h <= 120.0:
            return []

        st = str(style or "GLASS_ALUMINUM_20").strip().upper()
        is_wood_frame = st == "GLASS_FRAME_80"
        frame_w = min(80.0, single_w * 0.30, door_h * 0.20) if is_wood_frame else min(21.0, single_w * 0.15)
        # Khung nhôm mảnh dày 19mm đặt sát trước mặt thùng -> mặt ngoài phẳng tuyệt đối 0.00mm với mặt hồi phủ & cánh gỗ (600mm), 0 va chạm thùng
        d_outer_plane = cell.carcass_d + gap + t
        frame_d = t if is_wood_frame else min(20.0, max(t, t + gap - 0.5))
        dy0 = (cell.carcass_d + gap) if is_wood_frame else (d_outer_plane - frame_d)
        frame_mat = (
            ("MDF_CANH" if cell.door_material == "CANH_KINH" else cell.door_material)
            if is_wood_frame
            else "NHOM_KHUNG"
        )
        frame_role = "DOOR_GLASS_FRAME_WOOD" if is_wood_frame else "DOOR_GLASS_FRAME_ALU"

        parts: List[PartIR] = []
        for idx in range(count):
            dx0 = span_x0 + idx * (single_w + gap)
            swing = "LEFT" if (count == 1 or idx == 0) else "RIGHT"
            osym = OpeningSymbol(swing_dir=swing, hinge_side=swing, door_count=1)
            inner_gw = max(20.0, single_w - 2.0 * frame_w)
            inner_gh = max(40.0, door_h - 2.0 * frame_w)

            # 2 thanh khung đứng trái/phải
            parts.append(
                _make_box(
                    f"{cell.module_id}_GDOOR_{idx + 1}_STILE_L",
                    cell.module_id,
                    group,
                    frame_role,
                    frame_mat,
                    dx0,
                    dy0,
                    dz0,
                    frame_w,
                    frame_d,
                    door_h,
                    opening_symbol=osym,
                )
            )
            parts.append(
                _make_box(
                    f"{cell.module_id}_GDOOR_{idx + 1}_STILE_R",
                    cell.module_id,
                    group,
                    frame_role,
                    frame_mat,
                    dx0 + single_w - frame_w,
                    dy0,
                    dz0,
                    frame_w,
                    frame_d,
                    door_h,
                )
            )
            # 2 thanh khung ngang đáy/đỉnh (lọt giữa 2 thanh đứng -> 0 va chạm AABB)
            parts.append(
                _make_box(
                    f"{cell.module_id}_GDOOR_{idx + 1}_RAIL_BOT",
                    cell.module_id,
                    group,
                    frame_role,
                    frame_mat,
                    dx0 + frame_w,
                    dy0,
                    dz0,
                    inner_gw,
                    frame_d,
                    frame_w,
                )
            )
            parts.append(
                _make_box(
                    f"{cell.module_id}_GDOOR_{idx + 1}_RAIL_TOP",
                    cell.module_id,
                    group,
                    frame_role,
                    frame_mat,
                    dx0 + frame_w,
                    dy0,
                    dz0 + door_h - frame_w,
                    inner_gw,
                    frame_d,
                    frame_w,
                )
            )
            # Tấm kính cường lực 5mm lọt lòng khung (CANH_KINH)
            parts.append(
                _make_box(
                    f"{cell.module_id}_GDOOR_{idx + 1}_GLASS",
                    cell.module_id,
                    group,
                    "DOOR_GLASS",
                    "CANH_KINH",
                    dx0 + frame_w,
                    dy0 + (frame_d - 5.0) * 0.5,
                    dz0 + frame_w,
                    inner_gw,
                    5.0,
                    inner_gh,
                )
            )

        if is_wood_frame and audit_items is not None and door_h > self.anti_warp_h:
            audit_items.append(
                AuditItem(
                    code=f"ANTI_WARP_2000:{cell.module_id}",
                    level="WARN",
                    module_id=cell.module_id,
                    message=(
                        f"Cánh khung gỗ kính khoang {cell.module_id} cao {door_h:.1f}mm > {self.anti_warp_h:.0f}mm "
                        "— tự động bổ sung thanh chống cong cánh (ANTI_WARP_2000) vào BOM."
                    ),
                )
            )
        return parts

    def add_rod(self, cell: Cell, group: str, z_pos: Optional[float] = None) -> List[PartIR]:
        if cell.inner_w <= 40.0:
            return []
        rz = z_pos if z_pos is not None else (cell.z1 - 65.0)
        ymid = 0.5 * (cell.y0 + cell.y1)
        return [
            _make_box(
                part_id=f"{cell.module_id}_ROD",
                module_id=cell.module_id,
                group=group,
                role="HANGING_ROD",
                material_group="INOX_PHU_KIEN",
                x=cell.x0 + 5.0,
                y=ymid - 12.5,
                z=rz,
                w=cell.inner_w - 10.0,
                d=25.0,
                h=25.0,
            )
        ]

    def _build_kitchen_cell_appliances(
        self,
        cell: Cell,
        group: str,
        counter_height: Optional[float],
    ) -> List[PartIR]:
        """Sinh khối 3D thiết bị & phụ kiện minh họa sạch (layer 9. Phu kien, is_board=False)."""
        if not self.include_3d_appliances:
            return []
        role = cell.role
        ch = float(counter_height or 850.0)
        parts: List[PartIR] = []

        if role == "DISHWASHER":
            dw_w = max(200.0, cell.inner_w - 6.0)
            dw_d = max(400.0, cell.carcass_d - 10.0)
            dw_h = max(400.0, cell.z1 - 8.0)
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_DW_BODY", cell.module_id, group,
                    "APPLIANCE_DISHWASHER", "THIET_BI_INOX",
                    cell.x0 + 3.0, 20.0, 4.0, dw_w, dw_d, dw_h,
                )
            )
            # Bảng điều khiển màu đen trên mặt trước máy rửa bát
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_DW_PANEL", cell.module_id, group,
                    "APPLIANCE_DISHWASHER", "THIET_BI_DEN",
                    cell.x0 + 6.0, 20.0 + dw_d, dw_h - 115.0, dw_w - 6.0, 12.0, 105.0,
                )
            )
            return parts

        if role == "SINK":
            cw = 720.0
            cd = 420.0
            if cell.module and cell.module.cutout:
                cw, cd = float(cell.module.cutout.w), float(cell.module.cutout.d)
            elif cell.catalog_item and cell.catalog_item.cutout_mm:
                cw, cd = float(cell.catalog_item.cutout_mm.w), float(cell.catalog_item.cutout_mm.d)
            cw = min(cw, max(200.0, cell.inner_w - 20.0))
            cd = min(cd, max(200.0, cell.inner_d - 60.0))
            sx0 = cell.center_x - 0.5 * cw
            sy0 = max(cell.y0 + 30.0, (cell.carcass_d - cd) * 0.5)
            basin_h = 210.0
            # Hố chậu inox âm bàn đá + viền trên mặt đá
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_SINK_BASIN", cell.module_id, group,
                    "APPLIANCE_SINK", "THIET_BI_INOX",
                    sx0, sy0, ch - basin_h, cw, cd, basin_h - 15.0,
                )
            )
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_SINK_RIM", cell.module_id, group,
                    "APPLIANCE_SINK", "THIET_BI_INOX",
                    sx0 - 15.0, sy0 - 15.0, ch, cw + 30.0, cd + 30.0, 6.0,
                )
            )
            # Vòi rửa cổ ngỗng inox đứng sau hố chậu
            fx = cell.center_x - 16.0
            fy = max(25.0, sy0 - 42.0)
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_FAUCET_STEM", cell.module_id, group,
                    "APPLIANCE_FAUCET", "THIET_BI_INOX",
                    fx, fy, ch + 6.0, 32.0, 32.0, 290.0,
                )
            )
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_FAUCET_SPOUT", cell.module_id, group,
                    "APPLIANCE_FAUCET", "THIET_BI_INOX",
                    fx + 4.0, fy, ch + 272.0, 24.0, 170.0, 24.0,
                )
            )
            return parts

        if role == "COOKTOP":
            cw = 700.0
            cd = 400.0
            if cell.module and cell.module.cutout:
                cw, cd = float(cell.module.cutout.w), float(cell.module.cutout.d)
            elif cell.catalog_item and cell.catalog_item.cutout_mm:
                cw, cd = float(cell.catalog_item.cutout_mm.w), float(cell.catalog_item.cutout_mm.d)
            hw = min(cw + 40.0, cell.module_w - 20.0)
            hd = min(cd + 40.0, cell.carcass_d - 40.0)
            hx0 = cell.center_x - 0.5 * hw
            hy0 = max(45.0, (cell.carcass_d - hd) * 0.5)
            # Mặt kính bếp từ đen bóng nổi 8mm trên mặt đá
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_COOKTOP_GLASS", cell.module_id, group,
                    "APPLIANCE_COOKTOP", "THIET_BI_DEN",
                    hx0, hy0, ch, hw, hd, 8.0,
                )
            )
            # 2 tầng giá xoong nồi inox bên trong khoang bếp
            rack_w = max(120.0, cell.inner_w - 60.0)
            rack_d = max(120.0, cell.inner_d - 80.0)
            for idx in range(2):
                rz = cell.z0 + 45.0 + idx * (cell.inner_h * 0.48)
                parts.append(
                    _make_box(
                        f"{cell.module_id}_HW_POT_RACK_{idx + 1}", cell.module_id, group,
                        "HARDWARE_POT_RACK", "INOX_PHU_KIEN",
                        cell.x0 + 30.0, cell.y0 + 30.0, rz, rack_w, rack_d, 18.0,
                    )
                )
            return parts

        if role in {"CORNER_LAZY_SUSAN", "CORNER_UNIT"}:
            tray_w = max(160.0, cell.inner_w - 80.0)
            tray_d = max(160.0, cell.inner_d - 80.0)
            for idx in range(2):
                tz = cell.z0 + 120.0 + idx * (cell.inner_h * 0.42)
                parts.append(
                    _make_box(
                        f"{cell.module_id}_HW_CORNER_TRAY_{idx + 1}", cell.module_id, group,
                        "HARDWARE_CORNER_RACK", "INOX_PHU_KIEN",
                        cell.x0 + 40.0, cell.y0 + 40.0, tz, tray_w, tray_d, 22.0,
                    )
                )
            return parts

        if role == "DISH_RACK":
            rack_w = max(160.0, cell.inner_w - 30.0)
            rack_d = max(120.0, cell.inner_d - 45.0)
            for idx, frac in enumerate((0.18, 0.56), start=1):
                rz = cell.z0 + cell.inner_h * frac
                parts.append(
                    _make_box(
                        f"{cell.module_id}_HW_DISH_RACK_{idx}", cell.module_id, group,
                        "HARDWARE_DISH_RACK", "INOX_PHU_KIEN",
                        cell.x0 + 15.0, cell.y0 + 20.0, rz, rack_w, rack_d, 24.0,
                    )
                )
            return parts

        if role == "HOOD":
            hood_w = max(200.0, cell.inner_w - 10.0)
            hood_d = max(140.0, cell.inner_d - 2.0 * self.board_t - 10.0)
            # Thân motor hút mùi nằm giữa 2 thanh nẹp trước/sau (không vướng đợt ngang)
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_HOOD_BODY", cell.module_id, group,
                    "APPLIANCE_HOOD", "THIET_BI_INOX",
                    cell.x0 + 5.0, cell.y0 + self.board_t + 5.0, cell.run_z0 + 74.0, hood_w, hood_d, 175.0,
                )
            )
            # Mặt hút âm tủ lộ ra ở khoảng nâng +70mm phía dưới đáy cánh hút mùi
            visor_z0 = cell.run_z0 + 4.0
            visor_h = 58.0
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_HOOD_VISOR", cell.module_id, group,
                    "APPLIANCE_HOOD", "THIET_BI_DEN",
                    cell.x0 + 5.0, max(20.0, cell.y0), visor_z0, hood_w, max(160.0, cell.carcass_d - max(20.0, cell.y0) + 12.0), visor_h,
                )
            )
            return parts

        return parts

    def populate_cell(
        self,
        cell: Cell,
        group: str,
        cabinet_type: str,
        counter_height: Optional[float],
        audit_items: List[AuditItem],
    ) -> List[PartIR]:
        """Điền nội thất cho 1 `Cell` dựa trên `role`, `module`, và `catalog_item`."""
        if cell.is_floor_cavity:
            if cell.catalog_item is not None:
                audit_items.extend(
                    validate_item_fit(
                        cell.catalog_item,
                        inner_w=cell.inner_w,
                        inner_d=cell.inner_d,
                        inner_h=cell.inner_h,
                        counter_height=counter_height,
                        module_id=cell.module_id,
                    )
                )
            if cabinet_type == "kitchen":
                return self._build_kitchen_cell_appliances(cell, group=group, counter_height=counter_height)
            return []

        parts: List[PartIR] = []
        mod = cell.module
        item = cell.catalog_item
        rules = item.carcass_rules if item is not None else {}

        # Kiểm định CatalogItem vào audit_report
        if item is not None:
            audit_items.extend(
                validate_item_fit(
                    item,
                    inner_w=cell.inner_w,
                    inner_d=cell.inner_d,
                    inner_h=cell.inner_h,
                    counter_height=counter_height,
                    module_id=cell.module_id,
                )
            )

        role = cell.role
        default_doors = (
            mod.door_count
            if (mod is not None and mod.door_count is not None)
            else (2 if cell.module_w >= 550.0 else 1)
        )

        # ---- Nhánh Tủ Bếp ----
        if cabinet_type == "kitchen":
            handleless = self.kitchen_handle_mode != "HANDLES"
            add_handles = not handleless
            # Chuẩn cánh tủ bếp không tay nắm:
            # - BASE & Ngăn kéo: vát cạnh 45° 3D thật cạnh trên
            # - UPPER: cánh vát cạnh 45° cạnh dưới, dừng đúng đáy thùng (upper_z0 = đỉnh kính ốp, không thò đáy)
            # - CEILING / TALL_OVER: cánh vát cạnh 45° cạnh dưới + khe móc 25mm
            is_upper = cell.tier == "UPPER"
            is_ceiling = cell.tier in ("CEILING", "TALL_OVER")
            is_base = cell.tier == "BASE"
            door_beveled = handleless and (is_base or is_upper)
            door_bevel_edge = "BOTTOM" if is_upper else "TOP"
            base_finger_gap = self.base_door_top_drop if is_base else 0.0
            door_overhang = 0.0

            if rules.get("door_mode") == "DRAWER_FRONT" or role in {"COOKTOP", "POT_DRAWER"}:
                drw_n = (
                    mod.drawer_count
                    if (mod is not None and mod.drawer_count)
                    else int(rules.get("drawer_count", 2 if role in {"COOKTOP", "POT_DRAWER"} else 1))
                )
                drw_parts, _ = self.add_drawer_bank(
                    cell,
                    count=drw_n,
                    group=group,
                    outer_fronts=True,
                    beveled_45_front=handleless,
                    add_handles=add_handles,
                    top_finger_gap=base_finger_gap,
                )
                parts.extend(drw_parts)
                parts.extend(self._build_kitchen_cell_appliances(cell, group=group, counter_height=counter_height))
                return parts

            if role in {"KNIFE_BOARD", "PULLOUT_SPICE", "TRASH_BIN"}:
                drw_parts, _ = self.add_drawer_bank(
                    cell,
                    count=1,
                    group=group,
                    outer_fronts=True,
                    beveled_45_front=handleless,
                    add_handles=add_handles,
                    top_finger_gap=base_finger_gap,
                )
                parts.extend(drw_parts)
                return parts

            if role in {"CORNER_BLIND", "CORNER_LAZY_SUSAN", "CORNER_UNIT"} and is_base:
                blind_w = float(getattr(self, "_corner_blind_w", 0.0) or 0.0)
                if blind_w > 0.0 and cell.module_w > blind_w + 180.0:
                    open_w = cell.module_w - blind_w
                    corner_doors = (
                        mod.door_count
                        if (mod is not None and mod.door_count is not None and mod.door_count > 0)
                        else (2 if open_w >= 550.0 else 1)
                    )
                    if open_w < 360.0:
                        corner_doors = 1
                    gap = self.door_gap
                    t = self.board_t
                    top_clear = max(gap, float(base_finger_gap)) if base_finger_gap > 0.0 else gap
                    dz0 = cell.run_z0 + gap
                    door_h = (cell.run_z1 - top_clear) - dz0
                    dy0 = cell.carcass_d + gap
                    l_dir = str(getattr(self, "_l_direction", "RIGHT")).upper()
                    if l_dir == "LEFT":
                        blind_x0 = cell.module_x0 + gap
                        open_x0 = cell.module_x0 + blind_w
                    else:
                        open_x0 = cell.module_x0
                        blind_x0 = cell.module_x0 + open_w + gap
                    # Tấm mù che phần góc chết (sâu nhánh 2 + nẹp góc)
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_CORNER_BLIND_PANEL",
                            module_id=cell.module_id,
                            group=group,
                            role="CORNER_FILLER",
                            material_group=cell.door_material,
                            x=blind_x0,
                            y=dy0,
                            z=dz0,
                            w=max(20.0, blind_w - 2.0 * gap),
                            d=t,
                            h=door_h,
                        )
                    )
                    # Thanh hông giả đứng 100mm bắt bản lề cánh tủ góc dưới (chuẩn SX Bep aNguyen — dim 100.00)
                    stile_x = (
                        (cell.module_x0 + blind_w - t)
                        if l_dir == "LEFT"
                        else (cell.module_x0 + open_w)
                    )
                    stile_z0 = cell.run_z0 + t
                    stile_z1 = cell.run_z1 - 80.0
                    stile_d = min(100.0, max(40.0, cell.carcass_d - 2.0 * t - 20.0))
                    if stile_z1 - stile_z0 > 60.0 and cell.x0 <= stile_x and (stile_x + t) <= cell.x1:
                        parts.append(
                            _make_box(
                                part_id=f"{cell.module_id}_CORNER_HINGE_STILE_100",
                                module_id=cell.module_id,
                                group=group,
                                role="DIVIDER",
                                material_group=cell.material_group,
                                x=round(stile_x, 2),
                                y=round(cell.carcass_d - stile_d, 2),
                                z=round(stile_z0, 2),
                                w=t,
                                d=round(stile_d, 2),
                                h=round(stile_z1 - stile_z0, 2),
                            )
                        )
                    # Phần mặt thoáng mở cửa (1 hoặc 2 cánh)
                    avail_door_w = open_w - (corner_doors + 1) * gap
                    if avail_door_w > 40.0:
                        single_w = avail_door_w / corner_doors
                        for d_idx in range(corner_doors):
                            dx0 = open_x0 + gap + d_idx * (single_w + gap)
                            if corner_doors == 1:
                                swing = "LEFT" if l_dir != "LEFT" else "RIGHT"
                                hinge = swing
                            else:
                                swing = "LEFT" if d_idx == 0 else "RIGHT"
                                hinge = swing
                            if door_beveled:
                                parts.append(
                                    _make_beveled_door_45(
                                        part_id=f"{cell.module_id}_DOOR_{d_idx + 1}",
                                        module_id=cell.module_id,
                                        group=group,
                                        role="DOOR_BEVELED_45",
                                        material_group=cell.door_material,
                                        x=dx0,
                                        y=dy0,
                                        z=dz0,
                                        w=single_w,
                                        t=t,
                                        h=door_h,
                                        opening_symbol=OpeningSymbol(
                                            swing_dir=swing, hinge_side=hinge, door_count=1
                                        ),
                                        bevel_edge="TOP",
                                    )
                                )
                            else:
                                parts.append(
                                    _make_box(
                                        part_id=f"{cell.module_id}_DOOR_{d_idx + 1}",
                                        module_id=cell.module_id,
                                        group=group,
                                        role="DOOR_WOOD",
                                        material_group=cell.door_material,
                                        x=dx0,
                                        y=dy0,
                                        z=dz0,
                                        w=single_w,
                                        d=t,
                                        h=door_h,
                                        opening_symbol=OpeningSymbol(
                                            swing_dir=swing, hinge_side=hinge, door_count=1
                                        ),
                                    )
                                )
                    parts.extend(self._build_kitchen_cell_appliances(cell, group=group, counter_height=counter_height))
                    return parts

            if role == "HOOD" and is_upper:
                # Khoang hút mùi: 2 cánh gỗ che máy hút mùi, nâng đáy cánh lên 70mm (7cm) so với cánh xung quanh
                hood_doors = max(2, default_doors) if cell.module_w >= 500.0 else max(1, default_doors)
                parts.extend(
                    self.add_doors(
                        cell,
                        count=hood_doors,
                        group=group,
                        beveled_45=False,
                        audit_items=audit_items,
                        bottom_overhang=door_overhang,
                        bottom_raise=70.0,
                        add_handles=add_handles,
                        top_finger_gap=0.0,
                    )
                )
                parts.extend(self._build_kitchen_cell_appliances(cell, group=group, counter_height=counter_height))
                return parts

            if role in {"SINK", "RICE_BIN", "DISH_RACK", "HOOD", "CORNER_BLIND", "CORNER_LAZY_SUSAN", "CORNER_UNIT", "TALL_PANTRY"} or rules.get("no_middle_shelf"):
                parts.extend(
                    self.add_doors(
                        cell,
                        count=default_doors,
                        group=group,
                        beveled_45=door_beveled,
                        audit_items=audit_items,
                        bottom_overhang=door_overhang,
                        add_handles=add_handles,
                        bevel_edge=door_bevel_edge,
                        top_finger_gap=base_finger_gap,
                        flush_bottom=is_upper,
                    )
                )
                parts.extend(self._build_kitchen_cell_appliances(cell, group=group, counter_height=counter_height))
                return parts

            if role == "OVEN_BASE":
                # Khoang Lò nướng / Lò vi sóng đặt tủ bếp dưới (chuẩn SX Bep aNguyen + tham số hóa dồn ngăn kéo dưới)
                t = self.board_t
                gap = self.door_gap
                ov = (mod.module_overrides if mod is not None else {}) or {}
                oven_h_req = max(240.0, float(ov.get("oven_height") or 380.0))
                door_top_z = cell.run_z1 - max(gap, base_finger_gap)
                top_strip_h = 60.0
                rem_bot = (door_top_z - top_strip_h - oven_h_req) - cell.run_z0
                if rem_bot < 150.0:
                    top_strip_h = max(0.0, top_strip_h - (150.0 - rem_bot))
                z_oven_top = door_top_z - top_strip_h
                z_oven_bot = max(cell.z0 + t + 10.0, z_oven_top - oven_h_req)
                actual_oven_h = max(180.0, z_oven_top - z_oven_bot)

                # 1. Đợt nóc hốc lò (tránh cả thanh giằng sau TOP_RAIL_BACK lẫn thanh chặn khe trước ghép đôi 80mm)
                top_rail_z0 = cell.run_z1 - 80.0
                if z_oven_top + t <= top_rail_z0 - 0.5:
                    top_shelf_y0 = cell.y0
                    top_shelf_d = cell.inner_d
                else:
                    top_shelf_y0 = cell.y0 + t
                    top_shelf_d = max(100.0, (cell.carcass_d - 2.0 * t) - top_shelf_y0 - 0.5)
                if z_oven_top + t <= cell.z1 - 0.5:
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_OVEN_SHELF_TOP", cell.module_id, group, "SHELF",
                            cell.material_group, cell.x0, top_shelf_y0, z_oven_top, cell.inner_w, top_shelf_d, t,
                        )
                    )

                # 2. Tấm bịt mặt trước trên màu cánh (ngang đỉnh cánh bếp dưới, đáy bằng đáy đợt nóc hốc lò)
                dy0 = cell.carcass_d + gap
                fw = max(60.0, cell.module_w - 2.0 * gap)
                dx0 = cell.module_x0 + gap
                if top_strip_h >= 20.0:
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_OVEN_TOP_APRON", cell.module_id, group, "FRONT_APRON",
                            cell.door_material, dx0, dy0, z_oven_top, fw, t, top_strip_h,
                        )
                    )

                # 3. Đợt đỡ lò nướng (17mm sâu hết thùng)
                bot_shelf_z0 = z_oven_bot - t
                parts.append(
                    _make_box(
                        f"{cell.module_id}_OVEN_SHELF_BOT", cell.module_id, group, "SHELF",
                        cell.material_group, cell.x0, cell.y0, bot_shelf_z0, cell.inner_w, cell.inner_d, t,
                    )
                )

                # 4. Ngăn kéo bên dưới (dồn tự động theo chiều cao còn lại; <90mm lọt lòng thì đổi thành tấm bịt cố định)
                drawer_clear_h = bot_shelf_z0 - cell.z0
                has_drawer_box = drawer_clear_h >= 90.0
                if has_drawer_box:
                    drw_parts, _ = self.add_drawer_bank(
                        cell, count=1, group=group, outer_fronts=False, z_top_limit=bot_shelf_z0
                    )
                    # Lọc bỏ đợt che đỉnh ngăn kéo âm vì đã có đợt đỡ lò bot_shelf_z0
                    drw_parts = [p for p in drw_parts if not p.id.endswith("_DRW_TOP_SHELF")]
                    parts.extend(drw_parts)

                # Mặt ngăn kéo vát cạnh trên 45° để móc tay mở (chuẩn HANDLELESS) hoặc phẳng + tay nắm (HANDLES)
                drawer_front_z0 = cell.run_z0 + gap
                drawer_front_h = (z_oven_bot - gap) - drawer_front_z0
                if drawer_front_h >= 40.0:
                    if handleless and has_drawer_box:
                        parts.append(
                            _make_beveled_door_45(
                                f"{cell.module_id}_OVEN_DRW_FRONT", cell.module_id, group, "DOOR_BEVELED_45",
                                cell.door_material, dx0, dy0, drawer_front_z0, fw, t, drawer_front_h,
                                opening_symbol=OpeningSymbol(swing_dir="DRAWER", hinge_side="NONE", drawer_count=1),
                                bevel_edge="TOP",
                            )
                        )
                    else:
                        parts.append(
                            _make_box(
                                f"{cell.module_id}_OVEN_DRW_FRONT", cell.module_id, group,
                                "OUTER_DRAWER_BOX" if has_drawer_box else "FRONT_APRON",
                                cell.door_material, dx0, dy0, drawer_front_z0, fw, t, drawer_front_h,
                                opening_symbol=(
                                    OpeningSymbol(swing_dir="DRAWER", hinge_side="NONE", drawer_count=1)
                                    if has_drawer_box
                                    else None
                                ),
                            )
                        )
                        if add_handles and has_drawer_box:
                            handle_w = min(160.0, fw * 0.4)
                            parts.append(
                                _make_box(
                                    f"{cell.module_id}_OVEN_DRW_HANDLE", cell.module_id, group, "DOOR_HANDLE",
                                    "INOX_PHU_KIEN",
                                    dx0 + 0.5 * (fw - handle_w), dy0 + t, drawer_front_z0 + drawer_front_h - 32.0,
                                    handle_w, 20.0, 12.0,
                                )
                            )

                # 5. Khối 3D Lò nướng / Lò vi sóng minh họa đặt trong hốc (is_board=False)
                if self.include_3d_appliances and actual_oven_h >= 180.0:
                    ov_body_w = max(200.0, cell.inner_w - 16.0)
                    ov_body_d = max(250.0, cell.inner_d - 35.0)
                    ov_body_h = max(160.0, actual_oven_h - 14.0)
                    ov_x0 = cell.x0 + 0.5 * (cell.inner_w - ov_body_w)
                    ov_y0 = cell.y0 + 18.0
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_APPL_OVEN_BODY", cell.module_id, group, "APPLIANCE_OVEN",
                            "THIET_BI_DEN", ov_x0, ov_y0, z_oven_bot + 2.0, ov_body_w, ov_body_d, ov_body_h,
                        )
                    )
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_APPL_OVEN_FACE", cell.module_id, group, "APPLIANCE_OVEN",
                            "THIET_BI_DEN", cell.x0 + 2.0, cell.carcass_d + 1.0, z_oven_bot + 2.0,
                            max(200.0, cell.inner_w - 4.0), 16.0, max(160.0, actual_oven_h - 4.0),
                        )
                    )
                return parts

            if role == "OVEN_TOWER":
                # Tháp lò nướng: 2 ngăn kéo dưới -> hộc lò giữa -> cánh mở khoang trên
                t = self.board_t
                lower_top = min(cell.z0 + 700.0, cell.z0 + cell.inner_h * 0.35)
                oven_h = 600.0
                oven_top = min(lower_top + t + oven_h, cell.z1 - 350.0)
                shelf_d = max(cell.inner_d - 10.0, 40.0)
                drw_parts, _ = self.add_drawer_bank(
                    cell, count=2, group=group, outer_fronts=False, z_top_limit=lower_top
                )
                parts.extend(drw_parts)
                parts.append(
                    _make_box(
                        f"{cell.module_id}_OVEN_SHELF_BOT", cell.module_id, group, "SHELF",
                        cell.material_group, cell.x0, cell.y0, lower_top, cell.inner_w, shelf_d, t,
                    )
                )
                parts.append(
                    _make_box(
                        f"{cell.module_id}_OVEN_SHELF_TOP", cell.module_id, group, "SHELF",
                        cell.material_group, cell.x0, cell.y0, oven_top, cell.inner_w, shelf_d, t,
                    )
                )
                # Cánh phần dưới & phần trên (chừa hở mặt lò nướng ở giữa)
                gap = self.door_gap
                dy0 = cell.carcass_d + gap
                fw = cell.module_w - 2.0 * gap
                dx0 = cell.module_x0 + gap
                bot_door_h = (lower_top + t - cell.run_z0) - 2.0 * gap
                if bot_door_h > 100.0:
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_DOOR_BOT", cell.module_id, group, "DOOR_WOOD",
                            cell.door_material, dx0, dy0, cell.run_z0 + gap, fw, t, bot_door_h,
                            opening_symbol=OpeningSymbol(swing_dir="LEFT", hinge_side="LEFT", door_count=1),
                        )
                    )
                top_door_z0 = oven_top + t + gap
                top_door_h = (cell.run_z1 - gap) - top_door_z0
                if top_door_h > 100.0:
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_DOOR_TOP", cell.module_id, group, "DOOR_WOOD",
                            cell.door_material, dx0, dy0, top_door_z0, fw, t, top_door_h,
                            opening_symbol=OpeningSymbol(swing_dir="LEFT", hinge_side="LEFT", door_count=1),
                        )
                    )
                return parts

            # Khoang tủ bếp thường (BASE_STORAGE / PREP / UPPER_STORAGE / CEILING_STORAGE / FRIDGE_OVER)
            if is_ceiling or role in {"FRIDGE_OVER", "CEILING_STORAGE"}:
                shelf_n = 0
            elif cell.tier in ("BASE", "TALL"):
                shelf_n = 1
            else:
                shelf_n = 1 if cell.inner_h < 680.0 else 2
            parts.extend(self.add_shelves(cell, count=shelf_n, group=group))
            # Cánh khối kịch trần (T2):
            # - Cùng chiều sâu với T1 (350mm): vát cạnh đáy 45° + nâng khe móc 25-27mm với T1
            # - Nhô sâu hơn T1 (vd 600mm): phủ hết xuống bằng đáy thùng T2 (bottom_raise=0, flush_bottom=True), vát 45° móc từ gầm nhô
            ceil_bevel = handleless and is_ceiling
            ceil_flush_bot = bool(
                is_ceiling
                and mod is not None
                and (mod.module_overrides or {}).get("ceiling_flush_bottom")
            )
            is_flip_up_ceil = bool(
                is_ceiling
                and mod is not None
                and str((mod.module_overrides or {}).get("ceiling_door_style", "")).upper() == "FLIP_UP"
            )
            door_parts = self.add_doors(
                cell,
                count=(1 if is_flip_up_ceil else default_doors),
                group=group,
                beveled_45=(door_beveled or ceil_bevel),
                audit_items=audit_items,
                bottom_overhang=door_overhang,
                bottom_raise=(self.finger_gap if (ceil_bevel and not ceil_flush_bot) else 0.0),
                add_handles=add_handles,
                bevel_edge=("BOTTOM" if (is_upper or ceil_bevel) else "TOP"),
                top_finger_gap=base_finger_gap,
                flush_bottom=(is_upper or ceil_flush_bot),
            )
            if is_flip_up_ceil:
                for dp in door_parts:
                    if dp.role in ("DOOR_WOOD", "DOOR_BEVELED_45") and dp.opening_symbol is not None:
                        dp.opening_symbol.swing_dir = "UP"
                        dp.opening_symbol.hinge_side = "TOP"
            parts.extend(door_parts)
            return parts

        # ---- Nhánh Kệ TV / Vách TV ----
        if cabinet_type == "tv_unit":
            if role in {"TV_MEDIA_OPEN", "OPEN_SHELF"}:
                parts.extend(self.add_shelves(cell, count=1, group=group))
                return parts
            if role in {"TV_DRAWER", "DRAWER"}:
                drw_n = mod.drawer_count if (mod is not None and mod.drawer_count) else 1
                drw_parts, _ = self.add_drawer_bank(
                    cell,
                    count=drw_n,
                    group=group,
                    outer_fronts=True,
                    beveled_45_front=True,
                    add_handles=False,
                )
                parts.extend(drw_parts)
                return parts
            # TV_FLAP / TV_DOOR / mặc định: cánh vát 45° không tay nắm
            parts.extend(self.add_doors(cell, count=max(1, default_doors), group=group, beveled_45=True, add_handles=False))
            return parts

        # ---- Nhánh Tủ Lavabo ----
        if cabinet_type == "vanity":
            if role == "VANITY_BASIN":
                # Khoang chậu rửa: 2 cánh mở vát 45° không tay nắm, không đợt giữa để tránh ống xi-phông
                parts.extend(self.add_doors(cell, count=max(2, default_doors), group=group, beveled_45=True, add_handles=False))
                if self.include_3d_appliances:
                    ch = float(counter_height or 820.0)
                    cw = 520.0
                    cd = 350.0
                    if mod and mod.cutout:
                        cw, cd = float(mod.cutout.w), float(mod.cutout.d)
                    cw = min(cw, max(200.0, cell.inner_w - 24.0))
                    cd = min(cd, max(180.0, cell.inner_d - 60.0))
                    bx0 = cell.center_x - 0.5 * cw
                    by0 = max(cell.y0 + 25.0, (cell.carcass_d - cd) * 0.5)
                    # Lòng chậu lavabo + vòi rửa inox trên mặt đá (layer 9. Phu kien)
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_APPL_BASIN_BOWL", cell.module_id, group,
                            "APPLIANCE_SINK", "THIET_BI_INOX",
                            bx0, by0, ch - 165.0, cw, cd, 150.0,
                        )
                    )
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_APPL_BASIN_RIM", cell.module_id, group,
                            "APPLIANCE_SINK", "THIET_BI_INOX",
                            bx0 - 12.0, by0 - 12.0, ch, cw + 24.0, cd + 24.0, 8.0,
                        )
                    )
                    fx = cell.center_x - 14.0
                    fy = max(22.0, by0 - 38.0)
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_APPL_FAUCET_STEM", cell.module_id, group,
                            "APPLIANCE_FAUCET", "THIET_BI_INOX",
                            fx, fy, ch + 8.0, 28.0, 28.0, 175.0,
                        )
                    )
                    parts.append(
                        _make_box(
                            f"{cell.module_id}_APPL_FAUCET_SPOUT", cell.module_id, group,
                            "APPLIANCE_FAUCET", "THIET_BI_INOX",
                            fx + 4.0, fy, ch + 160.0, 20.0, 125.0, 20.0,
                        )
                    )
                return parts
            if role in {"VANITY_DRAWER", "DRAWER"}:
                drw_n = mod.drawer_count if (mod is not None and mod.drawer_count) else 2
                drw_parts, _ = self.add_drawer_bank(
                    cell,
                    count=drw_n,
                    group=group,
                    outer_fronts=True,
                    beveled_45_front=True,
                    add_handles=False,
                )
                parts.extend(drw_parts)
                return parts
            parts.extend(self.add_shelves(cell, count=1, group=group))
            parts.extend(self.add_doors(cell, count=default_doors, group=group, beveled_45=True, add_handles=False))
            return parts

        # ---- Nhánh Tủ Áo ----
        if cabinet_type == "wardrobe":
            mod_ov = (mod.module_overrides or {}) if mod is not None else {}
            if cell.tier == "UPPER":
                if role == "END_CURVED_SHELF":
                    # Kệ bo cong tầng trên dựng trực tiếp tại wardrobe.py (kèm cánh hông ROUNDED_TOP_COVER)
                    if self.wardrobe_led_mode in {"HORIZONTAL", "BOTH"} and cell.inner_w > 80.0:
                        parts.append(
                            _make_box(
                                f"{cell.module_id}_LED_TOP",
                                cell.module_id,
                                group,
                                "LED_STRIP_UNDER",
                                "LED_GAM_TU",
                                cell.x0 + 20.0,
                                max(cell.y0 + 20.0, cell.y1 - 50.0),
                                cell.z1 - 7.0,
                                max(40.0, cell.inner_w - 40.0),
                                18.0,
                                7.0,
                            )
                        )
                    return parts
                # Khoang kịch trần (bao gồm cả tầng trên của OPEN_SHELF giống sx T2 aTruong & Ảnh 4–5):
                # Chế độ cánh trên: AUTO (<= 650mm & rộng <= 1050mm -> 1 cánh lật ngang UP; ngược lại cánh mở dọc),
                # FLIP_UP (luôn 1 cánh lật ngang), HINGED (cánh mở dọc thẳng mạch tầng dưới)
                upper_bevel = self.wardrobe_upper_door_style != "HANDLE"
                tier_h_u = cell.run_z1 - cell.run_z0
                is_flip_up = (
                    role != "OPEN_SHELF"
                    and (
                        self.wardrobe_upper_door_mode == "FLIP_UP"
                        or (
                            self.wardrobe_upper_door_mode == "AUTO"
                            and tier_h_u <= 650.0
                            and cell.module_w <= 1050.0
                        )
                    )
                )
                if is_flip_up:
                    flip_parts = self.add_doors(
                        cell,
                        count=1,
                        group=group,
                        beveled_45=upper_bevel,
                        audit_items=audit_items,
                        bottom_raise=self.finger_gap if upper_bevel else 0.0,
                        add_handles=(not upper_bevel),
                        bevel_edge="BOTTOM",
                    )
                    for fp in flip_parts:
                        if fp.opening_symbol is not None:
                            fp.opening_symbol = OpeningSymbol(swing_dir="UP", hinge_side="TOP", door_count=1)
                    parts.extend(flip_parts)
                else:
                    upper_doors = (
                        (1 if cell.module_w < 550.0 else 2)
                        if role == "OPEN_SHELF"
                        else default_doors
                    )
                    parts.extend(
                        self.add_doors(
                            cell,
                            count=max(1, upper_doors),
                            group=group,
                            beveled_45=upper_bevel,
                            audit_items=audit_items,
                            bottom_raise=self.finger_gap if upper_bevel else 0.0,
                            add_handles=(not upper_bevel),
                            bevel_edge="BOTTOM",
                        )
                    )
                return parts

            # Tầng dưới tủ áo
            # 1) Hộc hở đầu hồi (`OPEN_SHELF` chuẩn Ảnh mẫu 4–5):
            #    - Hộc đáy đặc cao 400mm (từ sàn) có nắp đợt + cánh mở lọt lòng phẳng cánh + thanh chặn 60mm
            #    - Phần hở giữa chia 4 đợt đều (5 ô), đợt sâu bằng mặt cánh + LED âm đợt
            if role == "OPEN_SHELF":
                full_shelf_d = max(cell.inner_d, (cell.carcass_d + self.door_gap + self.board_t) - cell.y0)
                closed_top_z = min(cell.z1 - 300.0, max(cell.z0 + 200.0, 400.0))
                if closed_top_z > cell.z0 + 140.0:
                    # Tấm đợt đóng nắp hộc đáy 400mm (sâu bằng mặt cánh)
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_OPEN_BOT_TOP",
                            module_id=cell.module_id,
                            group=group,
                            role="SHELF",
                            material_group="MDF_CANH",
                            x=cell.x0,
                            y=cell.y0,
                            z=closed_top_z - self.board_t,
                            w=cell.inner_w,
                            d=full_shelf_d,
                            h=self.board_t,
                        )
                    )
                    # Cánh mở hộc đáy (phẳng mặt cánh, lọt lòng giữa 2 vách, chừa khe móc 25mm phía trên)
                    cover_h = max(60.0, (closed_top_z - self.board_t) - cell.z0 - self.finger_gap - 0.5 * self.door_gap)
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_OPEN_BOT_COVER",
                            module_id=cell.module_id,
                            group=group,
                            role="OPEN_SHELF_LOWER_COVER",
                            material_group="MDF_CANH",
                            x=cell.x0 + 0.5 * self.door_gap,
                            y=cell.carcass_d + self.door_gap,
                            z=cell.z0 + 0.5 * self.door_gap,
                            w=max(40.0, cell.inner_w - self.door_gap),
                            d=self.board_t,
                            h=cover_h,
                            opening_symbol=OpeningSymbol(swing_dir="LEFT", hinge_side="LEFT", door_count=1),
                        )
                    )
                    # Thanh chặn khe móc 60mm phía sau mép trên cánh đáy
                    stop_z = closed_top_z - self.board_t - 60.0
                    if stop_z > cell.z0 + 10.0:
                        parts.append(
                            _make_box(
                                part_id=f"{cell.module_id}_OPEN_BOT_STOP",
                                module_id=cell.module_id,
                                group=group,
                                role="DRAWER_FACE_STOP",
                                material_group=cell.material_group,
                                x=cell.x0,
                                y=cell.carcass_d - self.board_t,
                                z=stop_z,
                                w=cell.inner_w,
                                d=self.board_t,
                                h=60.0,
                            )
                        )
                    open_z0 = closed_top_z
                else:
                    open_z0 = cell.z0

                open_levels = max(2, min(6, int(mod_ov.get("levels", self.wardrobe_end_shelf_levels)) - 1))
                open_span = cell.z1 - open_z0
                step_h = open_span / (open_levels + 1)
                for idx in range(1, open_levels + 1):
                    sz = open_z0 + idx * step_h - 0.5 * self.board_t
                    if sz <= open_z0 + 40.0 or sz + self.board_t >= cell.z1 - 40.0:
                        continue
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_OPEN_SHELF_{idx}",
                            module_id=cell.module_id,
                            group=group,
                            role="SHELF",
                            material_group="MDF_CANH",
                            x=cell.x0,
                            y=cell.y0,
                            z=sz,
                            w=cell.inner_w,
                            d=full_shelf_d,
                            h=self.board_t,
                        )
                    )
                    if self.wardrobe_led_mode in {"HORIZONTAL", "BOTH"} and cell.inner_w > 80.0:
                        parts.append(
                            _make_box(
                                part_id=f"{cell.module_id}_LED_SHELF_{idx}",
                                module_id=cell.module_id,
                                group=group,
                                role="LED_STRIP_UNDER",
                                material_group="LED_GAM_TU",
                                x=cell.x0 + 20.0,
                                y=max(cell.y0 + 20.0, cell.y1 - 55.0),
                                z=sz - 7.0,
                                w=max(40.0, cell.inner_w - 40.0),
                                d=18.0,
                                h=7.0,
                            )
                        )
                if self.wardrobe_led_mode in {"HORIZONTAL", "BOTH"} and cell.inner_w > 80.0:
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_LED_TOP",
                            module_id=cell.module_id,
                            group=group,
                            role="LED_STRIP_UNDER",
                            material_group="LED_GAM_TU",
                            x=cell.x0 + 20.0,
                            y=max(cell.y0 + 20.0, cell.y1 - 55.0),
                            z=cell.z1 - 7.0,
                            w=max(40.0, cell.inner_w - 40.0),
                            d=18.0,
                            h=7.0,
                        )
                    )
                return parts

            if role == "END_CURVED_SHELF":
                levels = int(mod_ov.get("levels", self.wardrobe_end_shelf_levels))
                levels = max(3, min(7, levels))
                step_h = cell.inner_h / (levels + 1)
                shelf_d = max(cell.inner_d, 100.0)
                for idx in range(1, levels + 1):
                    sz = cell.z0 + idx * step_h - 0.5 * self.board_t
                    if sz <= cell.z0 + 40.0 or sz + self.board_t >= cell.z1 - 40.0:
                        continue
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_CURVED_SHELF_{idx}",
                            module_id=cell.module_id,
                            group=group,
                            role="CURVED_SHELF",
                            material_group="MDF_CANH",
                            x=cell.x0,
                            y=cell.y0,
                            z=sz,
                            w=cell.inner_w,
                            d=shelf_d,
                            h=self.board_t,
                        )
                    )
                    if self.wardrobe_led_mode in {"HORIZONTAL", "BOTH"} and cell.inner_w > 80.0:
                        parts.append(
                            _make_box(
                                part_id=f"{cell.module_id}_LED_SHELF_{idx}",
                                module_id=cell.module_id,
                                group=group,
                                role="LED_STRIP_UNDER",
                                material_group="LED_GAM_TU",
                                x=cell.x0 + 20.0,
                                y=max(cell.y0 + 20.0, cell.y1 - 55.0),
                                z=sz - 7.0,
                                w=max(40.0, cell.inner_w - 40.0),
                                d=18.0,
                                h=7.0,
                            )
                        )
                if self.wardrobe_led_mode in {"HORIZONTAL", "BOTH"} and cell.inner_w > 80.0:
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_LED_TOP",
                            module_id=cell.module_id,
                            group=group,
                            role="LED_STRIP_UNDER",
                            material_group="LED_GAM_TU",
                            x=cell.x0 + 20.0,
                            y=max(cell.y0 + 20.0, cell.y1 - 55.0),
                            z=cell.z1 - 7.0,
                            w=max(40.0, cell.inner_w - 40.0),
                            d=18.0,
                            h=7.0,
                        )
                    )
                return parts

            # 2) Cụm ngăn kéo ngoài (nếu drawer_count > 0) hoặc ngăn kéo âm (inner_drawers > 0)
            is_sliding_cell = (
                str(mod_ov.get("door_type") or self.wardrobe_door_type).strip().upper() == "SLIDING"
            )
            outer_drw = int(mod.drawer_count or 0) if (mod is not None and not is_sliding_cell) else 0
            inner_drw = int(mod.inner_drawers or 0) if (mod is not None and outer_drw == 0) else 0
            used_z = cell.z0
            door_bottom_raise = 0.0

            if outer_drw > 0:
                drw_zone_h = min(outer_drw * 195.0 + 30.0, cell.inner_h * 0.45)
                outer_top_z = cell.z0 + drw_zone_h
                use_bevel_drw = self.wardrobe_lower_handle_mode == "BEVELED_45"
                drw_parts, used_z = self.add_drawer_bank(
                    cell,
                    count=outer_drw,
                    group=group,
                    outer_fronts=True,
                    z_top_limit=outer_top_z,
                    add_hinge_spacer=False,
                    beveled_45_front=use_bevel_drw,
                    add_handles=(not use_bevel_drw),
                    top_finger_gap=self.finger_gap if use_bevel_drw else self.door_gap,
                )
                parts.extend(drw_parts)
                if outer_top_z + self.board_t < cell.z1 - 120.0:
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_OUTER_DRW_TOP_SHELF",
                            module_id=cell.module_id,
                            group=group,
                            role="SHELF",
                            material_group=cell.material_group,
                            x=cell.x0,
                            y=cell.y0,
                            z=outer_top_z,
                            w=cell.inner_w,
                            d=max(cell.inner_d - 10.0, 40.0),
                            h=self.board_t,
                        )
                    )
                    used_z = outer_top_z + self.board_t
                door_bottom_raise = max(0.0, (outer_top_z - cell.run_z0) + self.door_gap)
            elif inner_drw > 0:
                drw_zone_h = min(inner_drw * 190.0 + 40.0, cell.inner_h * 0.45)
                drw_parts, used_z = self.add_drawer_bank(
                    cell,
                    count=inner_drw,
                    group=group,
                    outer_fronts=False,
                    z_top_limit=cell.z0 + drw_zone_h,
                    add_hinge_spacer=(not is_sliding_cell),
                )
                parts.extend(drw_parts)

            # 3) Công thái học nội thất từng loại khoang
            if role in {"FOLDING", "SHELVES", "WARDROBE_SHELF"}:
                parts.extend(self.add_shelves(cell, count=4, group=group, z_min=used_z))
            elif role in {"TROUSER_RACK"} or (mod is not None and mod.hardware_code and "45" in str(mod.hardware_code)):
                # Giá treo quần âu dưới + đợt ngăn + suốt treo áo ngắn phía trên
                rack_z1 = min(cell.z1 - 750.0, used_z + 720.0)
                if rack_z1 > used_z + 350.0:
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_TROUSER_SHELF",
                            module_id=cell.module_id,
                            group=group,
                            role="SHELF",
                            material_group=cell.material_group,
                            x=cell.x0,
                            y=cell.y0,
                            z=rack_z1,
                            w=cell.inner_w,
                            d=max(cell.inner_d - 10.0, 40.0),
                            h=self.board_t,
                        )
                    )
                    # Khung giá treo quần âu 3D (INOX_PHU_KIEN, is_board=False)
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_TROUSER_RACK_HW",
                            module_id=cell.module_id,
                            group=group,
                            role="HARDWARE_TROUSER_RACK",
                            material_group="INOX_PHU_KIEN",
                            x=cell.x0 + 15.0,
                            y=cell.y0 + 30.0,
                            z=rack_z1 - 95.0,
                            w=max(40.0, cell.inner_w - 30.0),
                            d=max(100.0, cell.inner_d - 60.0),
                            h=65.0,
                        )
                    )
                    parts.extend(self.add_rod(cell, group=group, z_pos=cell.z1 - 65.0))
                else:
                    parts.extend(self.add_rod(cell, group=group, z_pos=cell.z1 - 65.0))
            elif role in {"HANGING_DOUBLE", "DOUBLE_HANG", "SHORT_HANG"}:
                mid_z = used_z + 0.5 * (cell.z1 - used_z)
                parts.extend(self.add_shelves(cell, count=1, group=group, z_min=used_z))
                parts.extend(self.add_rod(cell, group=group, z_pos=cell.z1 - 65.0))
                if mid_z - used_z > 650.0:
                    parts.extend(self.add_rod(cell, group=group, z_pos=mid_z - 65.0))
            else:
                # HANGING_LONG / LONG_HANG: 1 suốt treo áo dài (>=1350mm) + 1 đợt trên
                top_shelf_z = cell.z1 - 360.0
                if top_shelf_z > used_z + 1350.0:
                    parts.append(
                        _make_box(
                            part_id=f"{cell.module_id}_TOP_SHELF",
                            module_id=cell.module_id,
                            group=group,
                            role="SHELF",
                            material_group=cell.material_group,
                            x=cell.x0,
                            y=cell.y0,
                            z=top_shelf_z,
                            w=cell.inner_w,
                            d=max(cell.inner_d - 10.0, 40.0),
                            h=self.board_t,
                        )
                    )
                    parts.extend(self.add_rod(cell, group=group, z_pos=top_shelf_z - 65.0))
                else:
                    parts.extend(self.add_rod(cell, group=group, z_pos=cell.z1 - 65.0))

            # 4) Đèn LED âm tủ ABF_LED7 (ngang âm nóc / dọc hồi)
            if self.wardrobe_led_mode in {"HORIZONTAL", "BOTH"} and cell.inner_w > 80.0:
                parts.append(
                    _make_box(
                        part_id=f"{cell.module_id}_LED_TOP",
                        module_id=cell.module_id,
                        group=group,
                        role="LED_STRIP_UNDER",
                        material_group="LED_GAM_TU",
                        x=cell.x0 + 20.0,
                        y=max(cell.y0 + 20.0, cell.y1 - 50.0),
                        z=cell.z1 - 7.0,
                        w=max(40.0, cell.inner_w - 40.0),
                        d=18.0,
                        h=7.0,
                    )
                )
            if self.wardrobe_led_mode in {"VERTICAL", "BOTH"} and cell.inner_h > 300.0:
                parts.append(
                    _make_box(
                        part_id=f"{cell.module_id}_LED_VERT_L",
                        module_id=cell.module_id,
                        group=group,
                        role="LED_STRIP_VERTICAL",
                        material_group="LED_GAM_TU",
                        x=cell.x0,
                        y=max(cell.y0 + 20.0, cell.y1 - 50.0),
                        z=cell.z0 + 30.0,
                        w=7.0,
                        d=18.0,
                        h=max(100.0, cell.inner_h - 60.0),
                    )
                )

            # 5) Cánh khoang dưới: Bỏ qua nếu hệ cánh lùa (dựng chung dải ray+cánh lồng ở wardrobe.py)
            if is_sliding_cell:
                return parts

            mod_dm = str(mod.door_material or "").strip().upper() if mod is not None else ""
            if mod_ov.get("door_style"):
                mod_door_style = str(mod_ov.get("door_style")).strip().upper()
            elif mod_dm == "WOOD":
                mod_door_style = "WOOD_HINGED"
            elif mod_dm in {"CANH_KINH", "GLASS"}:
                mod_door_style = (
                    self.wardrobe_door_style
                    if self.wardrobe_door_style in {"GLASS_ALUMINUM_20", "GLASS_FRAME_80"}
                    else "GLASS_ALUMINUM_20"
                )
            elif self.wardrobe_door_style in {"GLASS_ALUMINUM_20", "GLASS_FRAME_80"}:
                mod_door_style = self.wardrobe_door_style
            else:
                mod_door_style = self.wardrobe_door_style
            if mod_door_style in {"GLASS_ALUMINUM_20", "GLASS_FRAME_80"}:
                parts.extend(
                    self.add_glass_doors(
                        cell,
                        count=default_doors,
                        group=group,
                        style=mod_door_style,
                        audit_items=audit_items,
                        bottom_raise=door_bottom_raise,
                    )
                )
            else:
                use_bevel = self.wardrobe_lower_handle_mode == "BEVELED_45"
                parts.extend(
                    self.add_doors(
                        cell,
                        count=default_doors,
                        group=group,
                        beveled_45=use_bevel,
                        audit_items=audit_items,
                        bottom_raise=door_bottom_raise,
                        add_handles=(not use_bevel),
                    )
                )
            return parts

        # Fallback chung cho hệ tủ khác
        parts.extend(self.add_shelves(cell, count=1, group=group))
        parts.extend(self.add_doors(cell, count=default_doors, group=group))
        return parts

