"""Lõi dựng tủ dùng chung MỘC v6 — Universal Shell + Cell Engine & Zero-Overlap AABB Gate.

Kiến trúc 4 lớp sạch, dùng chung cho mọi hệ tủ (Tủ Bếp chữ I, Tủ Áo, mở rộng Kệ TV/Lavabo):
1. ShellBuilder: Vỏ thùng (hồi trái/phải 17mm, đáy 17mm, nóc 17mm hoặc 2 thanh giằng đỉnh 80x17mm
   cho bếp dưới, hậu 8mm thụt 10mm, chân đế rỗng 17mm, phào nóc rỗng 17mm). Hỗ trợ cờ
   `separate_carcass=True` (như khoang chậu rửa WPB) và `floor_cavity=True` (như máy rửa bát).
2. DividerPlanner: Cắm đúng 1 vách ngăn chung 17mm giữa 2 khoang liền kề (ZERO vách đôi 34mm),
   trả về danh sách hộp lọt lòng chuẩn `Cell(x0, x1, y0, y1, z0, z1)`.
3. CellPopulator: 6 khối nội thất dùng chung (`Shelf`, `DrawerBank`, `Door`, `Rod`, `Empty`,
   `CatalogItem`) chỉ sinh hình học trong phạm vi `Cell` và áp `carcass_rules` từ `catalog_loader`.
4. Zero-Overlap AABB Gate (`check_aabb_overlaps`): Quét mọi cặp tấm ván 3D `BOX`, chặn 100%
   giao cắt vượt `eps=0.1mm`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from agents.catalog_loader import CatalogItem, get_item_by_code, validate_item_fit
from agents.config_loader import resolve_cabinet_params, resolve_module_params
from agents.schemas import (
    AuditItem,
    AuditReport,
    CabinetSpec,
    CompiledCabinet,
    MepPoint,
    ModuleSpec,
    OpeningSymbol,
    PartIR,
    Point3D,
    Size3D,
    Summary2D,
)

# Các nhóm vật liệu phi-ván không tham gia kiểm tra giao cắt ván gỗ
_NON_BOARD_MATERIAL_GROUPS: Set[str] = {
    "INOX_PHU_KIEN",
    "DA_MAT_BEP",
    "KINH_OP_BEP",
    "CANH_KINH",
    "NHOM_KHUNG",
    "KIM_LOAI",
    "THIET_BI_DEN",
    "THIET_BI_INOX",
    "THIET_BI_TU_LANH",
    "LED_GAM_TU",
}
_NON_BOARD_ROLES: Set[str] = {
    "HANGING_ROD",
    "DOOR_HANDLE",
    "COUNTERTOP",
    "BACKSPLASH",
    "TV",
    "SOUNDBAR",
    "LED_MIRROR",
    "APPLIANCE_SINK",
    "APPLIANCE_FAUCET",
    "APPLIANCE_COOKTOP",
    "APPLIANCE_HOOD",
    "APPLIANCE_DISHWASHER",
    "APPLIANCE_FRIDGE",
    "APPLIANCE_OVEN",
    "HARDWARE_DISH_RACK",
    "HARDWARE_POT_RACK",
    "HARDWARE_CORNER_RACK",
    "HARDWARE_PANTRY_RACK",
    "LED_STRIP_UNDER",
}


@dataclass
class Cell:
    """Hộp không gian lọt lòng chuẩn của 1 khoang tủ."""

    module_id: str
    role: str
    tier: str
    x0: float
    x1: float
    y0: float
    y1: float
    z0: float
    z1: float
    module_x0: float
    module_x1: float
    carcass_d: float
    run_z0: float
    run_z1: float
    material_group: str = "MDF_THUNG"
    door_material: str = "MDF_CANH"
    module: Optional[ModuleSpec] = None
    catalog_item: Optional[CatalogItem] = None
    is_floor_cavity: bool = False
    is_separate_carcass: bool = False

    @property
    def inner_w(self) -> float:
        return self.x1 - self.x0

    @property
    def inner_d(self) -> float:
        return self.y1 - self.y0

    @property
    def inner_h(self) -> float:
        return self.z1 - self.z0

    @property
    def module_w(self) -> float:
        return self.module_x1 - self.module_x0

    @property
    def center_x(self) -> float:
        return 0.5 * (self.module_x0 + self.module_x1)


@dataclass
class _ModulePlacement:
    module: ModuleSpec
    x0: float
    x1: float
    catalog_item: Optional[CatalogItem]
    separate_carcass: bool
    floor_cavity: bool
    material_group: str


def _make_box(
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
    opening_symbol: Optional[OpeningSymbol] = None,
) -> PartIR:
    return PartIR(
        id=part_id,
        module_id=module_id,
        group=group,
        role=role,
        material_group=material_group,
        geom_type="BOX",
        origin=Point3D(x=round(x, 4), y=round(y, 4), z=round(z, 4)),
        size=Size3D(w=round(w, 4), d=round(d, 4), h=round(h, 4)),
        opening_symbol=opening_symbol,
        skp_export=True,
        max_only=False,
    )


def _make_beveled_door_45(
    part_id: str,
    module_id: Optional[str],
    group: str,
    role: str,
    material_group: str,
    x: float,
    y: float,
    z: float,
    w: float,
    t: float,
    h: float,
    opening_symbol: Optional[OpeningSymbol] = None,
    bevel_edge: str = "TOP",
) -> PartIR:
    """Tạo cánh/mặt ngăn kéo vát cạnh 45° 3D thật (EXTRUDED_POLY mặt cắt YZ dọc theo chiều rộng X).

    Quy ước trục Y: `y = 0` là mặt TRONG (sát thùng tủ), `y = t` là mặt TIỀN (quay ra ngoài phòng).
    Mặt tiền (`y = t`) luôn phẳng thẳng đứng 100%; mặt vát 45° cắt ở MẶT TRONG (`y = 0 -> bevel`)
    để móc tay vào sau cánh (không bị lật ngược ra mặt tiền).
    """
    bevel = min(14.0, max(6.0, t - 3.0), h * 0.18)
    if str(bevel_edge).upper() == "BOTTOM":
        outer_2d: List[Tuple[float, float]] = [
            (round(bevel, 4), 0.0),
            (round(t, 4), 0.0),
            (round(t, 4), round(h, 4)),
            (0.0, round(h, 4)),
            (0.0, round(bevel, 4)),
        ]
    else:
        outer_2d = [
            (0.0, 0.0),
            (round(t, 4), 0.0),
            (round(t, 4), round(h, 4)),
            (round(bevel, 4), round(h, 4)),
            (0.0, round(h - bevel, 4)),
        ]
    return PartIR(
        id=part_id,
        module_id=module_id,
        group=group,
        role=role,
        material_group=material_group,
        geom_type="EXTRUDED_POLY",
        origin=Point3D(x=round(x, 4), y=round(y, 4), z=round(z, 4)),
        size=Size3D(w=round(w, 4), d=round(t, 4), h=round(h, 4)),
        extrude_plane="YZ",
        outer_2d=outer_2d,
        holes_2d=[],
        thickness=round(w, 4),
        opening_symbol=opening_symbol,
        skp_export=True,
        max_only=False,
    )


# ---------------------------------------------------------------------------
# LỚP 4: Zero-Overlap AABB Gate
# ---------------------------------------------------------------------------

def _part_world_aabb(p: PartIR) -> Tuple[float, float, float, float, float, float]:
    """Tính hộp bao AABB trong hệ tọa độ World có xét góc xoay `rotation_z` (độ)."""
    ox = float(p.origin.x)
    oy = float(p.origin.y)
    oz = float(p.origin.z)
    w = float(p.size.w)
    d = float(p.size.d)
    h = float(p.size.h)
    rot = float(p.rotation_z or 0.0)
    if abs(rot) <= 1e-6:
        return (ox, ox + w, oy, oy + d, oz, oz + h)

    rad = math.radians(rot)
    c = math.cos(rad)
    s = math.sin(rad)
    corners = (
        (0.0, 0.0),
        (w, 0.0),
        (w, d),
        (0.0, d),
    )
    xs = [ox + lx * c - ly * s for lx, ly in corners]
    ys = [oy + lx * s + ly * c for lx, ly in corners]
    return (min(xs), max(xs), min(ys), max(ys), oz, oz + h)


def _transform_part_to_segment(
    part: PartIR,
    seg_origin: Tuple[float, float],
    rot_deg: float,
    y_offset: float = 0.0,
) -> PartIR:
    """Biến đổi `PartIR` từ hệ tọa độ local của đoạn tường sang tọa độ World."""
    lx = float(part.origin.x)
    ly = float(part.origin.y) + float(y_offset)
    if abs(rot_deg) <= 1e-6:
        nx = seg_origin[0] + lx
        ny = seg_origin[1] + ly
    else:
        rad = math.radians(rot_deg)
        c = math.cos(rad)
        s = math.sin(rad)
        nx = seg_origin[0] + lx * c - ly * s
        ny = seg_origin[1] + lx * s + ly * c
    part.origin = Point3D(x=round(nx, 4), y=round(ny, 4), z=part.origin.z)
    part.rotation_z = round(float(part.rotation_z or 0.0) + float(rot_deg), 4)
    return part


def _transform_point_to_segment(
    lx: float,
    ly: float,
    seg_origin: Tuple[float, float],
    rot_deg: float,
) -> Tuple[float, float]:
    if abs(rot_deg) <= 1e-6:
        return (round(seg_origin[0] + lx, 2), round(seg_origin[1] + ly, 2))
    rad = math.radians(rot_deg)
    c = math.cos(rad)
    s = math.sin(rad)
    return (
        round(seg_origin[0] + lx * c - ly * s, 2),
        round(seg_origin[1] + lx * s + ly * c, 2),
    )


def _check_group_overlaps(
    items: List[Tuple[PartIR, float, float, float, float, float, float]],
    eps: float,
) -> List[str]:
    overlaps: List[str] = []
    n = len(items)
    for i in range(n):
        pi, ax0, ax1, ay0, ay1, az0, az1 = items[i]
        for j in range(i + 1, n):
            pj, bx0, bx1, by0, by1, bz0, bz1 = items[j]
            ox = min(ax1, bx1) - max(ax0, bx0)
            if ox <= eps:
                continue
            oy = min(ay1, by1) - max(ay0, by0)
            if oy <= eps:
                continue
            oz = min(az1, bz1) - max(az0, bz0)
            if oz <= eps:
                continue
            ix0 = max(ax0, bx0)
            iy0 = max(ay0, by0)
            iz0 = max(az0, bz0)
            overlaps.append(
                f"OVERLAP: {pi.id} ({pi.role}) <-> {pj.id} ({pj.role}) | "
                f"overlap=({ox:.2f}, {oy:.2f}, {oz:.2f})mm at ({ix0:.1f}, {iy0:.1f}, {iz0:.1f})"
            )
    return overlaps


def check_aabb_overlaps(parts: Sequence[PartIR], eps: float = 0.1) -> List[str]:
    """Cổng chống va chạm 3D: quét mọi cặp tấm ván `BOX` (có xét `rotation_z`) + mặt đá/kính ốp chữ L."""
    board_boxes: List[Tuple[PartIR, float, float, float, float, float, float]] = []
    countertop_boxes: List[Tuple[PartIR, float, float, float, float, float, float]] = []
    backsplash_boxes: List[Tuple[PartIR, float, float, float, float, float, float]] = []

    for p in parts:
        role_u = str(p.role or "").strip().upper()
        mat_u = str(p.material_group or "").strip().upper()
        if role_u == "COUNTERTOP":
            countertop_boxes.append((p, *_part_world_aabb(p)))
            continue
        if role_u == "BACKSPLASH":
            backsplash_boxes.append((p, *_part_world_aabb(p)))
            continue
        if p.geom_type != "BOX" and not (
            p.geom_type == "EXTRUDED_POLY" and role_u in {"DOOR_BEVELED_45", "OUTER_DRAWER_BOX"}
        ):
            continue
        if role_u in _NON_BOARD_ROLES or mat_u in _NON_BOARD_MATERIAL_GROUPS:
            continue
        board_boxes.append((p, *_part_world_aabb(p)))

    overlaps: List[str] = []
    overlaps.extend(_check_group_overlaps(board_boxes, eps=eps))
    overlaps.extend(_check_group_overlaps(countertop_boxes, eps=eps))
    overlaps.extend(_check_group_overlaps(backsplash_boxes, eps=eps))
    return overlaps


# ---------------------------------------------------------------------------
# LỚP 1 & 2: ShellBuilder + DividerPlanner
# ---------------------------------------------------------------------------

class DividerPlanner:
    """Chia dải khoang liên tiếp bằng 1 vách ngăn chung 17mm (ZERO vách đôi 34mm)."""

    def __init__(
        self,
        board_t: float = 17.0,
        back_t: float = 8.0,
        back_recess: float = 10.0,
    ) -> None:
        self.board_t = float(board_t)
        self.back_t = float(back_t)
        self.back_recess = float(back_recess)

    def plan_run(
        self,
        run_id: str,
        group: str,
        tier: str,
        placements: List[_ModulePlacement],
        carcass_d: float,
        run_z0: float,
        run_z1: float,
        omit_bottom: bool = False,
    ) -> Tuple[List[PartIR], List[Cell]]:
        """Tạo vách ngăn chung 17mm và danh sách `Cell` lọt lòng cho 1 dải thùng liên tục."""
        t = self.board_t
        y_inner_0 = self.back_recess + self.back_t
        z_inner_0 = run_z0 if omit_bottom else (run_z0 + t)
        z_inner_1 = run_z1 - t
        mat = placements[0].material_group

        parts: List[PartIR] = []
        cells: List[Cell] = []

        # Tọa độ vách ngăn chung giữa khoang i và khoang i+1: đặt đúng tim biên chung
        divider_ranges: List[Tuple[float, float]] = []
        for idx in range(len(placements) - 1):
            boundary_x = placements[idx].x1
            dx0 = boundary_x - 0.5 * t
            dx1 = boundary_x + 0.5 * t
            divider_ranges.append((dx0, dx1))
            parts.append(
                _make_box(
                    part_id=f"{run_id}_DIV_{idx + 1}",
                    module_id=placements[idx].module.id,
                    group=group,
                    role="DIVIDER",
                    material_group=mat,
                    x=dx0,
                    y=0.0,
                    z=z_inner_0,
                    w=t,
                    d=carcass_d,
                    h=z_inner_1 - z_inner_0,
                )
            )

        run_x0 = placements[0].x0
        run_x1 = placements[-1].x1

        for idx, pl in enumerate(placements):
            cell_x0 = (run_x0 + t) if idx == 0 else divider_ranges[idx - 1][1]
            cell_x1 = (run_x1 - t) if idx == len(placements) - 1 else divider_ranges[idx][0]
            door_mat = str(pl.module.door_material or "MDF_CANH")

            # Hậu tủ 8mm nằm lọt lòng đúng phạm vi Cell (0 giao cắt với hồi/vách/đáy/nóc)
            # Riêng khoang Lavabo (VANITY_BASIN): chừa hở phần dưới cho ống xi-phông thoát nước
            mod_role_u = str(pl.module.role or "").strip().upper()
            if mod_role_u == "VANITY_BASIN":
                back_h = min(160.0, max(80.0, (z_inner_1 - z_inner_0) * 0.35))
                back_z0 = z_inner_1 - back_h
            else:
                back_h = z_inner_1 - z_inner_0
                back_z0 = z_inner_0

            parts.append(
                _make_box(
                    part_id=f"{pl.module.id}_BACK",
                    module_id=pl.module.id,
                    group=group,
                    role="BACK_PANEL",
                    material_group="MDF_HAU",
                    x=cell_x0,
                    y=self.back_recess,
                    z=back_z0,
                    w=cell_x1 - cell_x0,
                    d=self.back_t,
                    h=back_h,
                )
            )

            cells.append(
                Cell(
                    module_id=pl.module.id,
                    role=str(pl.module.role or "").strip().upper(),
                    tier=tier,
                    x0=cell_x0,
                    x1=cell_x1,
                    y0=y_inner_0,
                    y1=carcass_d,
                    z0=z_inner_0,
                    z1=z_inner_1,
                    module_x0=pl.x0,
                    module_x1=pl.x1,
                    carcass_d=carcass_d,
                    run_z0=run_z0,
                    run_z1=run_z1,
                    material_group=pl.material_group,
                    door_material=door_mat,
                    module=pl.module,
                    catalog_item=pl.catalog_item,
                    is_floor_cavity=False,
                    is_separate_carcass=pl.separate_carcass,
                )
            )

        return parts, cells


class ShellBuilder:
    """Dựng vỏ thùng 17mm, thanh giằng đỉnh bếp dưới, chân đế rỗng 17mm và phào nóc rỗng 17mm."""

    def __init__(
        self,
        board_t: float = 17.0,
        back_t: float = 8.0,
        back_recess: float = 10.0,
        plinth_brace_step: float = 500.0,
        door_gap: float = 2.0,
    ) -> None:
        self.board_t = float(board_t)
        self.back_t = float(back_t)
        self.back_recess = float(back_recess)
        self.plinth_brace_step = float(plinth_brace_step)
        self.door_gap = float(door_gap)
        self.divider_planner = DividerPlanner(
            board_t=self.board_t,
            back_t=self.back_t,
            back_recess=self.back_recess,
        )

    def build_run_shell(
        self,
        run_id: str,
        group: str,
        tier: str,
        placements: List[_ModulePlacement],
        carcass_d: float,
        run_z0: float,
        run_z1: float,
        use_top_rails: bool = False,
        plinth_h: float = 0.0,
        plinth_recess: float = 0.0,
        top_filler_h: float = 0.0,
        plinth_front_y: Optional[float] = None,
        side_to_floor: bool = False,
        double_plinth_front: bool = False,
        top_finger_stop_h: float = 0.0,
        add_wall_cleats: bool = False,
        wall_cleat_h: float = 60.0,
        omit_bottom_with_60mm_rails: bool = False,
        add_front_joint_blocker_60: bool = False,
    ) -> Tuple[List[PartIR], List[Cell]]:
        """Dựng toàn bộ vỏ + vách ngăn chung + hậu + chân đế/phào rỗng cho 1 dải thùng."""
        t = self.board_t
        run_x0 = placements[0].x0
        run_x1 = placements[-1].x1
        run_w = run_x1 - run_x0
        run_h = run_z1 - run_z0
        mat = placements[0].material_group
        first_mod_id = placements[0].module.id

        extend_sides_to_floor = (
            side_to_floor and plinth_h > 0.0 and run_z0 >= plinth_h - 1e-6
        )
        side_z0 = 0.0 if extend_sides_to_floor else run_z0
        side_h = run_z1 if extend_sides_to_floor else run_h

        parts: List[PartIR] = []

        # 1. Hồi trái & Hồi phải (17mm)
        parts.append(
            _make_box(
                part_id=f"{run_id}_SIDE_L",
                module_id=first_mod_id,
                group=group,
                role="SIDE_LEFT",
                material_group=mat,
                x=run_x0,
                y=0.0,
                z=side_z0,
                w=t,
                d=carcass_d,
                h=side_h,
            )
        )
        parts.append(
            _make_box(
                part_id=f"{run_id}_SIDE_R",
                module_id=placements[-1].module.id,
                group=group,
                role="SIDE_RIGHT",
                material_group=mat,
                x=run_x1 - t,
                y=0.0,
                z=side_z0,
                w=t,
                d=carcass_d,
                h=side_h,
            )
        )

        inner_span_w = run_w - 2.0 * t

        # 2. Đáy thùng (17mm, lọt giữa 2 hồi) — bỏ đáy khi nối trực tiếp lên nóc khối dưới bằng 2 thanh 60mm
        if not omit_bottom_with_60mm_rails:
            parts.append(
                _make_box(
                    part_id=f"{run_id}_BOTTOM",
                    module_id=first_mod_id,
                    group=group,
                    role="BOTTOM_PANEL",
                    material_group=mat,
                    x=run_x0 + t,
                    y=0.0,
                    z=run_z0,
                    w=inner_span_w,
                    d=carcass_d,
                    h=t,
                )
            )

        # 3. Nóc thùng (tủ trên/áo) hoặc đỉnh mở dùng thanh giằng đứng trước/sau 80mm (bếp dưới chuẩn SX Bep aNguyen)
        stop_h = min(float(top_finger_stop_h), max(0.0, run_h - 2.0 * t)) if use_top_rails else 0.0
        if not use_top_rails:
            parts.append(
                _make_box(
                    part_id=f"{run_id}_TOP",
                    module_id=first_mod_id,
                    group=group,
                    role="TOP_PANEL",
                    material_group=mat,
                    x=run_x0 + t,
                    y=0.0,
                    z=run_z1 - t,
                    w=inner_span_w,
                    d=carcass_d,
                    h=t,
                )
            )

        # 4. Chân đế rỗng 17mm (nằm dưới đáy thùng, z = [0, plinth_h])
        if plinth_h > 0.0 and run_z0 >= plinth_h - 1e-6:
            parts.extend(
                self._build_hollow_plinth(
                    run_id=run_id,
                    group=group,
                    x0=run_x0,
                    x1=run_x1,
                    carcass_d=carcass_d,
                    plinth_h=plinth_h,
                    plinth_recess=plinth_recess,
                    material_group=mat,
                    plinth_front_y=plinth_front_y,
                    inset_between_sides=extend_sides_to_floor,
                    double_front=double_plinth_front,
                )
            )

        # 5. Phào nóc rỗng 17mm (nằm trên nóc thùng, z = [run_z1, run_z1 + top_filler_h])
        if top_filler_h > 0.0:
            parts.extend(
                self._build_hollow_top_filler(
                    run_id=run_id,
                    group=group,
                    x0=run_x0,
                    x1=run_x1,
                    carcass_d=carcass_d,
                    z0=run_z1,
                    filler_h=top_filler_h,
                    material_group=placements[0].module.door_material or "MDF_CANH",
                )
            )

        # 6. Vách ngăn chung 17mm + Hậu 8mm + Danh sách Cell
        div_parts, cells = self.divider_planner.plan_run(
            run_id=run_id,
            group=group,
            tier=tier,
            placements=placements,
            carcass_d=carcass_d,
            run_z0=run_z0,
            run_z1=run_z1,
            omit_bottom=omit_bottom_with_60mm_rails,
        )
        parts.extend(div_parts)

        # 6a. Khớp nối 2 khối trên-dưới chuẩn xưởng (Khach bep aTruong):
        # - Trùng chiều sâu (omit_bottom_with_60mm_rails): bỏ đáy, gắn thanh chặn khe trước 60mm + thanh giằng sau 60mm (MDF_THUNG)
        # - Lệch chiều sâu (add_front_joint_blocker_60): giữ đáy kín che gầm nhô ra + thanh chặn khe trước lên đủ cao độ 60mm
        if omit_bottom_with_60mm_rails:
            cleat_y = self.back_recess + self.back_t
            for c in cells:
                if c.inner_w < 2.0 * t or c.inner_h < 40.0:
                    continue
                jh = min(60.0, max(20.0, c.inner_h - 10.0))
                parts.append(
                    _make_box(
                        part_id=f"{c.module_id}_JOINT_BLOCKER_60",
                        module_id=c.module_id,
                        group=group,
                        role="JOINT_BLOCKER_60",
                        material_group=c.material_group,
                        x=c.x0,
                        y=carcass_d - t,
                        z=run_z0,
                        w=c.inner_w,
                        d=t,
                        h=jh,
                    )
                )
                if carcass_d - t > cleat_y + t + 5.0:
                    parts.append(
                        _make_box(
                            part_id=f"{c.module_id}_JOINT_CLEAT_BACK_60",
                            module_id=c.module_id,
                            group=group,
                            role="WALL_CLEAT",
                            material_group=c.material_group,
                            x=c.x0,
                            y=cleat_y,
                            z=run_z0,
                            w=c.inner_w,
                            d=t,
                            h=jh,
                        )
                    )
        elif add_front_joint_blocker_60:
            for c in cells:
                if c.inner_w < 2.0 * t or c.inner_h < 40.0:
                    continue
                bh = min(max(20.0, 60.0 - t), max(20.0, c.inner_h - 10.0))
                parts.append(
                    _make_box(
                        part_id=f"{c.module_id}_JOINT_BLOCKER_60",
                        module_id=c.module_id,
                        group=group,
                        role="JOINT_BLOCKER_60",
                        material_group=c.material_group,
                        x=c.x0,
                        y=carcass_d - t,
                        z=run_z0 + t,
                        w=c.inner_w,
                        d=t,
                        h=bh,
                    )
                )

        # 6b. Giằng đỉnh đứng tủ dưới chuẩn SX Bep aNguyen (không dùng thanh nằm ngang):
        # - Mặt trước: thanh chặn khe trên 80mm ghép đôi 2x17mm (lọt từng khoang, mặt trước bằng mặt thùng)
        # - Mặt sau: 1 thanh giằng đứng 17mm cao 80mm sát sau ván hậu (lọt từng khoang -> 0 va chạm DIV/BACK)
        if use_top_rails:
            rail_h = stop_h if stop_h > 0.0 else min(80.0, max(20.0, run_h - 2.0 * t))
            back_rail_y = self.back_recess + self.back_t
            for c in cells:
                if c.inner_w < 2.0 * t:
                    continue
                if stop_h > 0.0:
                    parts.append(
                        _make_box(
                            part_id=f"{c.module_id}_FINGER_STOP_TOP_OUTER",
                            module_id=c.module_id,
                            group=group,
                            role="FINGER_STOP_TOP",
                            material_group=c.material_group,
                            x=c.x0,
                            y=carcass_d - t,
                            z=run_z1 - stop_h,
                            w=c.inner_w,
                            d=t,
                            h=stop_h,
                        )
                    )
                    parts.append(
                        _make_box(
                            part_id=f"{c.module_id}_FINGER_STOP_TOP_INNER",
                            module_id=c.module_id,
                            group=group,
                            role="FINGER_STOP_TOP",
                            material_group=c.material_group,
                            x=c.x0,
                            y=carcass_d - 2.0 * t,
                            z=run_z1 - stop_h,
                            w=c.inner_w,
                            d=t,
                            h=stop_h,
                        )
                    )
                else:
                    parts.append(
                        _make_box(
                            part_id=f"{c.module_id}_TOP_RAIL_FRONT",
                            module_id=c.module_id,
                            group=group,
                            role="TOP_RAIL_FRONT",
                            material_group=c.material_group,
                            x=c.x0,
                            y=carcass_d - t,
                            z=run_z1 - rail_h,
                            w=c.inner_w,
                            d=t,
                            h=rail_h,
                        )
                    )
                # Thanh giằng đứng phía sau 17mm cao 80mm sát sau ván hậu
                if carcass_d - 2.0 * t > back_rail_y + t + 10.0:
                    parts.append(
                        _make_box(
                            part_id=f"{c.module_id}_TOP_RAIL_BACK",
                            module_id=c.module_id,
                            group=group,
                            role="TOP_RAIL_BACK",
                            material_group=c.material_group,
                            x=c.x0,
                            y=back_rail_y,
                            z=run_z1 - rail_h,
                            w=c.inner_w,
                            d=t,
                            h=rail_h,
                        )
                    )

        # 7. Thanh giằng treo tường sau (chuẩn Bep aNhat: 60mm sát sau hậu tủ trên T1/T2)
        if add_wall_cleats and wall_cleat_h > 0.0:
            cleat_y = self.back_recess + self.back_t
            for c in cells:
                if c.inner_h < 2.2 * wall_cleat_h or c.inner_w < 2.0 * t:
                    continue
                if c.role == "HOOD":
                    continue
                if not omit_bottom_with_60mm_rails:
                    parts.append(
                        _make_box(
                            part_id=f"{c.module_id}_WALL_CLEAT_BOT",
                            module_id=c.module_id,
                            group=group,
                            role="WALL_CLEAT",
                            material_group=c.material_group,
                            x=c.x0,
                            y=cleat_y,
                            z=c.z0,
                            w=c.inner_w,
                            d=t,
                            h=wall_cleat_h,
                        )
                    )
                parts.append(
                    _make_box(
                        part_id=f"{c.module_id}_WALL_CLEAT_TOP",
                        module_id=c.module_id,
                        group=group,
                        role="WALL_CLEAT",
                        material_group=c.material_group,
                        x=c.x0,
                        y=cleat_y,
                        z=c.z1 - wall_cleat_h,
                        w=c.inner_w,
                        d=t,
                        h=wall_cleat_h,
                    )
                )

        return parts, cells

    def _build_hollow_plinth(
        self,
        run_id: str,
        group: str,
        x0: float,
        x1: float,
        carcass_d: float,
        plinth_h: float,
        plinth_recess: float,
        material_group: str,
        plinth_front_y: Optional[float] = None,
        inset_between_sides: bool = False,
        double_front: bool = False,
    ) -> List[PartIR]:
        t = self.board_t
        px0 = x0 + t if inset_between_sides else x0
        pw = (x1 - x0) - (2.0 * t if inset_between_sides else 0.0)
        ref_y = float(plinth_front_y) if plinth_front_y is not None else carcass_d
        front_t_total = 2.0 * t if double_front else t
        front_y = max(ref_y - plinth_recess, front_t_total + t + 20.0)
        parts: List[PartIR] = [
            _make_box(
                part_id=f"{run_id}_PLINTH_FRONT",
                module_id=None,
                group=group,
                role="PLINTH",
                material_group=material_group,
                x=px0,
                y=front_y - t,
                z=0.0,
                w=pw,
                d=t,
                h=plinth_h,
            ),
            _make_box(
                part_id=f"{run_id}_PLINTH_BACK",
                module_id=None,
                group=group,
                role="PLINTH",
                material_group=material_group,
                x=px0,
                y=0.0,
                z=0.0,
                w=pw,
                d=t,
                h=plinth_h,
            ),
        ]
        if double_front:
            parts.append(
                _make_box(
                    part_id=f"{run_id}_PLINTH_FRONT_INNER",
                    module_id=None,
                    group=group,
                    role="PLINTH",
                    material_group=material_group,
                    x=px0,
                    y=front_y - 2.0 * t,
                    z=0.0,
                    w=pw,
                    d=t,
                    h=plinth_h,
                )
            )
        brace_d = front_y - t - front_t_total
        if inset_between_sides:
            if brace_d > 10.0 and pw > t:
                num_spans = max(1, int(math.ceil(pw / self.plinth_brace_step)))
                step = pw / num_spans
                for i in range(1, num_spans):
                    bx = px0 + i * step - 0.5 * t
                    if bx > px0 and bx + t < px0 + pw:
                        parts.append(
                            _make_box(
                                part_id=f"{run_id}_PLINTH_BRACE_{i}",
                                module_id=None,
                                group=group,
                                role="PLINTH",
                                material_group=material_group,
                                x=bx,
                                y=t,
                                z=0.0,
                                w=t,
                                d=brace_d,
                                h=plinth_h,
                            )
                        )
        elif brace_d > 10.0 and pw >= 2.0 * t:
            num_spans = max(1, int(math.ceil((pw - t) / self.plinth_brace_step)))
            step = (pw - t) / num_spans
            for i in range(num_spans + 1):
                bx = px0 + i * step
                parts.append(
                    _make_box(
                        part_id=f"{run_id}_PLINTH_BRACE_{i + 1}",
                        module_id=None,
                        group=group,
                        role="PLINTH",
                        material_group=material_group,
                        x=bx,
                        y=t,
                        z=0.0,
                        w=t,
                        d=brace_d,
                        h=plinth_h,
                    )
                )
        return parts

    def _build_hollow_top_filler(
        self,
        run_id: str,
        group: str,
        x0: float,
        x1: float,
        carcass_d: float,
        z0: float,
        filler_h: float,
        material_group: str,
        flush_with_door: bool = True,
        door_gap: Optional[float] = None,
    ) -> List[PartIR]:
        """Phào nóc kịch trần đóng kín 4 mặt, mặt trước phẳng bằng mặt cánh tủ (carcass_d + door_gap + t)."""
        t = self.board_t
        w = x1 - x0
        gap = self.door_gap if door_gap is None else float(door_gap)
        front_y = (carcass_d + gap) if flush_with_door else (carcass_d - t)
        parts: List[PartIR] = [
            _make_box(
                part_id=f"{run_id}_TOP_FILLER_FRONT",
                module_id=None,
                group=group,
                role="TOP_FILLER",
                material_group=material_group,
                x=x0,
                y=front_y,
                z=z0,
                w=w,
                d=t,
                h=filler_h,
            ),
            _make_box(
                part_id=f"{run_id}_TOP_FILLER_BACK",
                module_id=None,
                group=group,
                role="TOP_FILLER",
                material_group="MDF_THUNG",
                x=x0,
                y=0.0,
                z=z0,
                w=w,
                d=t,
                h=filler_h,
            ),
        ]
        side_d = front_y - t
        if side_d > 10.0 and w >= 2.0 * t:
            parts.append(
                _make_box(
                    part_id=f"{run_id}_TOP_FILLER_SIDE_L",
                    module_id=None,
                    group=group,
                    role="TOP_FILLER",
                    material_group=material_group,
                    x=x0,
                    y=t,
                    z=z0,
                    w=t,
                    d=side_d,
                    h=filler_h,
                )
            )
            parts.append(
                _make_box(
                    part_id=f"{run_id}_TOP_FILLER_SIDE_R",
                    module_id=None,
                    group=group,
                    role="TOP_FILLER",
                    material_group=material_group,
                    x=x1 - t,
                    y=t,
                    z=z0,
                    w=t,
                    d=side_d,
                    h=filler_h,
                )
            )
        return parts


# ---------------------------------------------------------------------------
# LỚP 3: CellPopulator (6 khối nội thất dùng chung)
# ---------------------------------------------------------------------------

class CellPopulator:
    """Sinh hình học nội thất bên trong phạm vi 1 `Cell`: Shelf, DrawerBank, Door, Rod, Empty, CatalogItem."""

    def __init__(
        self,
        board_t: float = 17.0,
        back_t: float = 8.0,
        door_gap: float = 2.0,
        finger_gap: float = 25.0,
        base_door_top_drop: Optional[float] = None,
        door_stop: float = 50.0,
        anti_warp_h: float = 2000.0,
        kitchen_handle_mode: str = "HANDLELESS",
        include_3d_appliances: bool = True,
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

        # Thanh đệm bản lề dạng hộp rỗng 17mm khi là ngăn kéo âm trong tủ áo cánh mở
        left_inset = 13.0
        right_inset = 13.0
        if add_hinge_spacer and cell.inner_w > 180.0:
            spacer_h = min((z_top_limit or (cell.z0 + count * 190.0)) - cell.z0, cell.inner_h)
            spacer_d = min(self.door_stop, cell.inner_d - 20.0)
            parts.append(
                _make_box(
                    part_id=f"{cell.module_id}_HINGE_SPACER_L",
                    module_id=cell.module_id,
                    group=group,
                    role="DRAWER_HINGE_SPACER",
                    material_group=cell.material_group,
                    x=cell.x0,
                    y=cell.y1 - 30.0 - spacer_d,
                    z=cell.z0,
                    w=t,
                    d=spacer_d,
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
                    x=cell.x1 - t,
                    y=cell.y1 - 30.0 - spacer_d,
                    z=cell.z0,
                    w=t,
                    d=spacer_d,
                    h=spacer_h,
                )
            )
            left_inset = t + 13.0
            right_inset = t + 13.0

        bx0 = cell.x0 + left_inset
        bx1 = cell.x1 - right_inset
        bw = bx1 - bx0
        if bw <= 2.0 * t + 20.0:
            return parts, cell.z0

        by0 = cell.y0 + 10.0
        by1 = cell.y1 - (15.0 if outer_fronts else 35.0)
        bd = by1 - by0
        if bd <= 2.0 * t + 20.0:
            return parts, cell.z0

        top_z = z_top_limit if z_top_limit is not None else cell.z1
        avail_h = top_z - cell.z0
        slot_h = avail_h / count
        box_h = min(max(slot_h - self.finger_gap - 10.0, 90.0), 165.0)

        for idx in range(count):
            bz0 = cell.z0 + idx * slot_h + 10.0
            if bz0 + box_h > top_z - 5.0:
                box_h = max(60.0, top_z - 5.0 - bz0)
            prefix = f"{cell.module_id}_DRW_{idx + 1}"
            # 4 thành ngăn kéo 17mm + đáy 8mm lọt giữa (0 giao cắt)
            parts.append(
                _make_box(
                    f"{prefix}_SIDE_L", cell.module_id, group, "DRAWER_SIDE_L",
                    cell.material_group, bx0, by0, bz0, t, bd, box_h,
                )
            )
            parts.append(
                _make_box(
                    f"{prefix}_SIDE_R", cell.module_id, group, "DRAWER_SIDE_R",
                    cell.material_group, bx1 - t, by0, bz0, t, bd, box_h,
                )
            )
            parts.append(
                _make_box(
                    f"{prefix}_BACK", cell.module_id, group, "DRAWER_BACK",
                    cell.material_group, bx0 + t, by0, bz0, bw - 2.0 * t, t, box_h,
                )
            )
            parts.append(
                _make_box(
                    f"{prefix}_SUBFRONT", cell.module_id, group, "DRAWER_SUBFRONT",
                    cell.material_group, bx0 + t, by1 - t, bz0, bw - 2.0 * t, t, box_h,
                )
            )
            parts.append(
                _make_box(
                    f"{prefix}_BOTTOM", cell.module_id, group, "DRAWER_BOTTOM",
                    "MDF_HAU", bx0 + t, by0 + t, bz0, bw - 2.0 * t, bd - 2.0 * t, bt,
                )
            )

            if outer_fronts:
                # Mặt ngăn kéo ngoài thay cánh cửa
                gap = self.door_gap
                top_clear = max(gap, float(top_finger_gap)) if top_finger_gap > 0.0 else gap
                between_fg = max(gap, self.finger_gap) if beveled_45_front else gap
                run_h = cell.run_z1 - cell.run_z0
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
                run_h = cell.run_z1 - cell.run_z0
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

        # Đợt che đỉnh cụm ngăn kéo âm (trong tủ áo)
        used_top_z = top_z
        if not outer_fronts and top_z + t < cell.z1 - 40.0:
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
                    d=max(cell.inner_d - 10.0, 40.0),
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
            if cell.tier == "UPPER":
                # Khoang kịch trần: không đợt giữa (để vali/chăn màn), cánh vát 45° cạnh dưới + khe móc 25mm
                parts.extend(
                    self.add_doors(
                        cell,
                        count=default_doors,
                        group=group,
                        beveled_45=True,
                        audit_items=audit_items,
                        bottom_raise=self.finger_gap,
                        add_handles=False,
                        bevel_edge="BOTTOM",
                    )
                )
                return parts

            # Tầng dưới tủ áo
            inner_drw = mod.inner_drawers if (mod is not None and mod.inner_drawers) else 0
            used_z = cell.z0
            if inner_drw > 0:
                drw_zone_h = min(inner_drw * 190.0 + 40.0, cell.inner_h * 0.45)
                drw_parts, used_z = self.add_drawer_bank(
                    cell,
                    count=inner_drw,
                    group=group,
                    outer_fronts=False,
                    z_top_limit=cell.z0 + drw_zone_h,
                    add_hinge_spacer=True,
                )
                parts.extend(drw_parts)

            if role in {"FOLDING", "SHELVES", "WARDROBE_SHELF"}:
                parts.extend(self.add_shelves(cell, count=4, group=group, z_min=used_z))
            elif role in {"HANGING_DOUBLE", "SHORT_HANG"}:
                mid_z = used_z + 0.5 * (cell.z1 - used_z)
                parts.extend(self.add_shelves(cell, count=1, group=group, z_min=used_z))
                parts.extend(self.add_rod(cell, group=group, z_pos=cell.z1 - 65.0))
                if mid_z - used_z > 650.0:
                    parts.extend(self.add_rod(cell, group=group, z_pos=mid_z - 65.0))
            else:
                # Mặc định: 1 suốt treo đồ dài + 1 đợt trên
                top_shelf_z = cell.z1 - 360.0
                if top_shelf_z > used_z + 900.0:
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

            parts.extend(
                self.add_doors(cell, count=default_doors, group=group, beveled_45=False, audit_items=audit_items)
            )
            return parts

        # Fallback chung cho hệ tủ khác
        parts.extend(self.add_shelves(cell, count=1, group=group))
        parts.extend(self.add_doors(cell, count=default_doors, group=group))
        return parts


# ---------------------------------------------------------------------------
# Hàm biên dịch công khai: compile_universal()
# ---------------------------------------------------------------------------

def _group_into_runs(
    modules: List[ModuleSpec],
    base_dir: Optional[Path] = None,
    start_x: float = 0.0,
    force_material_group: Optional[str] = None,
    max_run_length_mm: Optional[float] = None,
) -> List[List[_ModulePlacement]]:
    """Gom dãy khoang theo trục X thành các dải thùng liên tục (tách riêng khi separate_carcass, floor_cavity, hoặc vượt khổ ván)."""
    runs: List[List[_ModulePlacement]] = []
    current_run: List[_ModulePlacement] = []
    cursor_x = float(start_x)

    for mod in modules:
        x0 = cursor_x
        x1 = cursor_x + float(mod.width)
        cursor_x = x1

        cat_item = get_item_by_code(mod.hardware_code, base_dir=base_dir) if mod.hardware_code else None
        rules = cat_item.carcass_rules if cat_item is not None else {}
        role_u = str(mod.role or "").strip().upper()

        floor_cavity = bool(
            rules.get("floor_cavity")
            or mod.module_overrides.get("floor_cavity")
            or role_u in {"DISHWASHER", "FRIDGE"}
        )
        separate_carcass = bool(
            rules.get("separate_carcass")
            or mod.module_overrides.get("separate_carcass")
            or role_u in {"SINK", "HOOD"}
        )
        mat_group = str(
            force_material_group
            or mod.module_overrides.get("material_group")
            or rules.get("material_group")
            or ("WPB_THUNG" if role_u in {"SINK", "VANITY_BASIN"} else "MDF_THUNG")
        )

        pl = _ModulePlacement(
            module=mod,
            x0=x0,
            x1=x1,
            catalog_item=cat_item,
            separate_carcass=separate_carcass,
            floor_cavity=floor_cavity,
            material_group=mat_group,
        )

        if floor_cavity or separate_carcass:
            if current_run:
                runs.append(current_run)
                current_run = []
            runs.append([pl])
        else:
            exceeds_sheet = (
                max_run_length_mm is not None
                and current_run
                and (pl.x1 - current_run[0].x0) > float(max_run_length_mm) + 1e-6
            )
            if current_run and (current_run[-1].material_group != mat_group or exceeds_sheet):
                runs.append(current_run)
                current_run = [pl]
            else:
                current_run.append(pl)

    if current_run:
        runs.append(current_run)
    return runs


def _build_countertop_and_backsplash(
    total_w: float,
    base_depth: float,
    counter_h: float,
    stone_t: float,
    stone_overhang: float,
    backsplash_h: float,
    base_cells: List[Cell],
    stone_x0: float = 0.0,
    stone_x1: Optional[float] = None,
    backsplash_x0: float = 0.0,
    backsplash_x1: Optional[float] = None,
    id_prefix: str = "KITCHEN",
    include_backsplash: bool = True,
    stone_apron_h: float = 0.0,
) -> Tuple[List[PartIR], List[MepPoint]]:
    """Tạo mặt đá COUNTERTOP (EXTRUDED_POLY đục lỗ chậu/bếp từ), kính ốp BACKSPLASH và điểm MEP."""
    parts: List[PartIR] = []
    mep_points: List[MepPoint] = []
    stone_d = base_depth + stone_overhang
    stone_z0 = counter_h - stone_t
    sx0 = float(stone_x0)
    sx1 = float(stone_x1) if stone_x1 is not None else float(total_w)
    stone_w = max(0.0, sx1 - sx0)

    outer_2d: List[Tuple[float, float]] = [
        (0.0, 0.0),
        (round(stone_w, 4), 0.0),
        (round(stone_w, 4), round(stone_d, 4)),
        (0.0, round(stone_d, 4)),
    ]
    holes_2d: List[List[Tuple[float, float]]] = []

    for cell in base_cells:
        cx = cell.center_x
        if cell.role in {"SINK", "VANITY_BASIN"}:
            cw = 520.0 if cell.role == "VANITY_BASIN" else 720.0
            cd = 350.0 if cell.role == "VANITY_BASIN" else 420.0
            if cell.module and cell.module.cutout:
                cw, cd = float(cell.module.cutout.w), float(cell.module.cutout.d)
            elif cell.catalog_item and cell.catalog_item.cutout_mm:
                cw, cd = float(cell.catalog_item.cutout_mm.w), float(cell.catalog_item.cutout_mm.d)
            cw = min(cw, max(120.0, cell.inner_w - 20.0))
            cd = min(cd, max(120.0, stone_d - 110.0))
            hx0 = (cx - sx0) - 0.5 * cw
            hy0 = max(55.0, (stone_d - cd) * 0.5)
            if hx0 > 10.0 and hx0 + cw < stone_w - 10.0:
                holes_2d.append(
                    [
                        (round(hx0, 4), round(hy0, 4)),
                        (round(hx0 + cw, 4), round(hy0, 4)),
                        (round(hx0 + cw, 4), round(hy0 + cd, 4)),
                        (round(hx0, 4), round(hy0 + cd, 4)),
                    ]
                )
            mep_points.append(
                MepPoint(
                    type="NUOC",
                    code="CAP_THOAT_NUOC_LAVABO" if cell.role == "VANITY_BASIN" else "CAP_THOAT_NUOC_CHAU",
                    x=round(cx, 2),
                    y=0.0,
                    elevation_z=520.0 if cell.role == "VANITY_BASIN" else 500.0,
                    ref_z="FLOOR",
                    label=(
                        f"Cấp/thoát nước Lavabo ({cell.module_id})"
                        if cell.role == "VANITY_BASIN"
                        else f"Cấp/thoát nước chậu rửa ({cell.module_id})"
                    ),
                )
            )
        elif cell.role == "COOKTOP":
            cw = 700.0
            cd = 400.0
            if cell.module and cell.module.cutout:
                cw, cd = float(cell.module.cutout.w), float(cell.module.cutout.d)
            elif cell.catalog_item and cell.catalog_item.cutout_mm:
                cw, cd = float(cell.catalog_item.cutout_mm.w), float(cell.catalog_item.cutout_mm.d)
            cw = min(cw, max(120.0, cell.inner_w - 20.0))
            hx0 = (cx - sx0) - 0.5 * cw
            hy0 = max(65.0, (stone_d - cd) * 0.5)
            if hx0 > 10.0 and hx0 + cw < stone_w - 10.0:
                holes_2d.append(
                    [
                        (round(hx0, 4), round(hy0, 4)),
                        (round(hx0 + cw, 4), round(hy0, 4)),
                        (round(hx0 + cw, 4), round(hy0 + cd, 4)),
                        (round(hx0, 4), round(hy0 + cd, 4)),
                    ]
                )
            mep_points.append(
                MepPoint(
                    type="DIEN",
                    code="CB_BEP_TU_32A",
                    x=round(cx, 2),
                    y=0.0,
                    elevation_z=550.0,
                    ref_z="FLOOR",
                    label=f"Nguồn bếp từ 32A ({cell.module_id})",
                )
            )
        elif cell.role == "OVEN_BASE":
            mep_points.append(
                MepPoint(
                    type="DIEN",
                    code="CB_LO_NUONG_20A",
                    x=round(cx, 2),
                    y=0.0,
                    elevation_z=550.0,
                    ref_z="FLOOR",
                    label=f"Nguồn lò nướng / vi sóng 20A ({cell.module_id})",
                )
            )
        elif cell.role == "DISHWASHER":
            mep_points.append(
                MepPoint(
                    type="DIEN",
                    code="O_CAM_MRB_16A",
                    x=round(cx, 2),
                    y=0.0,
                    elevation_z=450.0,
                    ref_z="FLOOR",
                    label=f"Nguồn & nước Máy rửa bát ({cell.module_id})",
                )
            )

    if stone_w > 20.0:
        parts.append(
            PartIR(
                id=f"{id_prefix}_COUNTERTOP",
                module_id=None,
                group="COUNTERTOP",
                role="COUNTERTOP",
                material_group="DA_MAT_BEP",
                geom_type="EXTRUDED_POLY",
                origin=Point3D(x=round(sx0, 4), y=0.0, z=round(stone_z0, 4)),
                size=Size3D(w=round(stone_w, 4), d=round(stone_d, 4), h=round(stone_t, 4)),
                extrude_plane="XY",
                outer_2d=outer_2d,
                holes_2d=holes_2d,
                thickness=round(stone_t, 4),
                skp_export=True,
                max_only=False,
            )
        )
        apron_drop = max(0.0, float(stone_apron_h) - float(stone_t))
        if apron_drop > 1.0:
            apron_d = max(12.0, min(20.0, float(stone_overhang)))
            parts.append(
                _make_box(
                    part_id=f"{id_prefix}_STONE_APRON",
                    module_id=None,
                    group="COUNTERTOP",
                    role="STONE_APRON",
                    material_group="DA_MAT_BEP",
                    x=sx0,
                    y=stone_d - apron_d,
                    z=stone_z0 - apron_drop,
                    w=stone_w,
                    d=apron_d,
                    h=apron_drop,
                )
            )

    if include_backsplash:
        bx0 = float(backsplash_x0)
        bx1 = float(backsplash_x1) if backsplash_x1 is not None else float(total_w)
        bs_w = max(0.0, bx1 - bx0)
        if bs_w > 20.0:
            parts.append(
                _make_box(
                    part_id=f"{id_prefix}_BACKSPLASH",
                    module_id=None,
                    group="BACKSPLASH",
                    role="BACKSPLASH",
                    material_group="KINH_OP_BEP",
                    x=bx0,
                    y=0.0,
                    z=counter_h,
                    w=bs_w,
                    d=8.0,
                    h=backsplash_h,
                )
            )

    return parts, mep_points


def _compile_tier(
    tier_name: str,
    group_name: str,
    modules: List[ModuleSpec],
    depth: float,
    z0: float,
    z1: float,
    cabinet_type: str,
    use_top_rails: bool,
    plinth_h: float,
    plinth_recess: float,
    top_filler_h: float,
    counter_height: Optional[float],
    shell_builder: ShellBuilder,
    populator: CellPopulator,
    audit_items: List[AuditItem],
    base_dir: Optional[Path] = None,
    start_x: float = 0.0,
    run_prefix: str = "",
    force_material_group: Optional[str] = None,
    plinth_flush_to_door: bool = False,
    side_to_floor: bool = False,
    double_plinth_front: bool = False,
    top_finger_stop_h: float = 0.0,
    max_run_length_mm: Optional[float] = None,
    add_wall_cleats: bool = False,
    wall_cleat_h: float = 60.0,
    omit_bottom_with_60mm_rails: bool = False,
    add_front_joint_blocker_60: bool = False,
) -> Tuple[List[PartIR], List[Cell]]:
    t = shell_builder.board_t
    door_gap = populator.door_gap
    carcass_d = depth - t - door_gap
    runs = _group_into_runs(
        modules,
        base_dir=base_dir,
        start_x=start_x,
        force_material_group=force_material_group,
        max_run_length_mm=max_run_length_mm,
    )
    all_parts: List[PartIR] = []
    all_cells: List[Cell] = []

    for run_idx, run in enumerate(runs, start=1):
        run_id = f"{run_prefix}{tier_name}_RUN_{run_idx}"
        if len(run) == 1 and run[0].floor_cavity:
            pl = run[0]
            role_u = str(pl.module.role or "").strip().upper()
            cav_x0 = pl.x0
            # Nếu máy rửa bát nằm ở biên trái cụm tủ dưới (x0 == start_x, ở đầu tường hoặc sát hồi Tủ lạnh)
            # và có dư >= 615mm: thêm hồi đỡ đá 17mm đặt sát biên ngoài / sát hồi tủ lạnh (lọt lòng còn ~603mm)
            if role_u == "DISHWASHER" and abs(pl.x0 - start_x) <= 1e-3 and (pl.x1 - pl.x0) >= 615.0:
                all_parts.append(
                    _make_box(
                        part_id=f"{run_prefix}{pl.module.id}_END_SUPPORT_L",
                        module_id=pl.module.id,
                        group=group_name,
                        role="SIDE_LEFT",
                        material_group=pl.module.door_material or "MDF_CANH",
                        x=pl.x0,
                        y=0.0,
                        z=0.0,
                        w=t,
                        d=carcass_d,
                        h=z1,
                    )
                )
                cav_x0 = pl.x0 + t

            cavity_cell = Cell(
                module_id=pl.module.id,
                role=role_u,
                tier=tier_name,
                x0=cav_x0,
                x1=pl.x1,
                y0=0.0,
                y1=depth,
                z0=0.0,
                z1=z1,
                module_x0=pl.x0,
                module_x1=pl.x1,
                carcass_d=carcass_d,
                run_z0=0.0,
                run_z1=z1,
                material_group=pl.material_group,
                module=pl.module,
                catalog_item=pl.catalog_item,
                is_floor_cavity=True,
                is_separate_carcass=True,
            )
            all_cells.append(cavity_cell)
            all_parts.extend(
                populator.populate_cell(
                    cell=cavity_cell,
                    group=group_name,
                    cabinet_type=cabinet_type,
                    counter_height=counter_height,
                    audit_items=audit_items,
                )
            )
            continue

        if len(run) == 1 and str(run[0].module.role or "").strip().upper() == "HOOD" and tier_name == "UPPER":
            # Tách khối khoang hút mùi (chuẩn xưởng mới):
            # - 2 khối tủ trên trái/phải có hồi riêng kết thúc sát mép hút mùi
            # - Ở giữa KHÔNG có tấm đợt/đáy ngang; dùng 2 thanh nẹp đứng trước & sau cao 80mm đặt cách đáy tủ 150mm
            # - Hậu 8mm chạy từ đáy thanh nẹp sau (z0 + 150mm) lên sát nóc; 2 cánh phẳng nâng +70mm bắt vào hồi 2 khối kế bên
            pl = run[0]
            has_left_adj = run_idx > 1
            has_right_adj = run_idx < len(runs)
            hx0 = pl.x0 if has_left_adj else (pl.x0 + t)
            hx1 = pl.x1 if has_right_adj else (pl.x1 - t)
            hw = max(100.0, hx1 - hx0)
            hood_rail_z0 = z0 + 150.0
            hood_rail_h = 80.0
            mat_h = pl.material_group
            if not has_left_adj:
                all_parts.append(
                    _make_box(
                        f"{run_id}_HOOD_SIDE_L", pl.module.id, group_name,
                        "SIDE_LEFT", mat_h,
                        pl.x0, 0.0, z0, t, carcass_d, z1 - z0,
                    )
                )
            if not has_right_adj:
                all_parts.append(
                    _make_box(
                        f"{run_id}_HOOD_SIDE_R", pl.module.id, group_name,
                        "SIDE_RIGHT", mat_h,
                        pl.x1 - t, 0.0, z0, t, carcass_d, z1 - z0,
                    )
                )
            # 2 thanh nẹp chặn đứng trước & sau cao 80mm, cách đáy tủ 150mm (thoát hầu hết máy hút mùi & ống Ø150)
            all_parts.append(
                _make_box(
                    f"{run_id}_HOOD_RAIL_FRONT", pl.module.id, group_name,
                    "HOOD_RAIL_FRONT", mat_h,
                    hx0, carcass_d - t, hood_rail_z0, hw, t, hood_rail_h,
                )
            )
            all_parts.append(
                _make_box(
                    f"{run_id}_HOOD_RAIL_BACK", pl.module.id, group_name,
                    "HOOD_RAIL_BACK", mat_h,
                    hx0, shell_builder.back_recess + shell_builder.back_t, hood_rail_z0, hw, t, hood_rail_h,
                )
            )
            # Nóc khoang hút mùi
            all_parts.append(
                _make_box(
                    f"{run_id}_HOOD_TOP", pl.module.id, group_name,
                    "TOP_PANEL", mat_h,
                    hx0, 0.0, z1 - t, hw, carcass_d, t,
                )
            )
            # Hậu 8mm chạy từ đáy thanh nẹp sau (z0 + 150mm) lên sát nóc
            h_back_z0 = hood_rail_z0
            h_back_h = max(60.0, (z1 - t) - h_back_z0)
            all_parts.append(
                _make_box(
                    f"{pl.module.id}_BACK", pl.module.id, group_name,
                    "BACK_PANEL", "MDF_HAU",
                    hx0, shell_builder.back_recess, h_back_z0, hw, shell_builder.back_t, h_back_h,
                )
            )
            if top_filler_h > 0.0:
                all_parts.extend(
                    shell_builder._build_hollow_top_filler(
                        run_id=run_id,
                        group=group_name,
                        x0=pl.x0,
                        x1=pl.x1,
                        carcass_d=carcass_d,
                        z0=z1,
                        filler_h=top_filler_h,
                        material_group=pl.module.door_material or "MDF_CANH",
                    )
                )
            hood_cell = Cell(
                module_id=pl.module.id,
                role="HOOD",
                tier=tier_name,
                x0=hx0,
                x1=hx1,
                y0=shell_builder.back_recess + shell_builder.back_t,
                y1=carcass_d,
                z0=h_back_z0,
                z1=z1 - t,
                module_x0=pl.x0,
                module_x1=pl.x1,
                carcass_d=carcass_d,
                run_z0=z0,
                run_z1=z1,
                material_group=mat_h,
                door_material=str(pl.module.door_material or "MDF_CANH"),
                module=pl.module,
                catalog_item=pl.catalog_item,
                is_floor_cavity=False,
                is_separate_carcass=True,
            )
            all_cells.append(hood_cell)
            all_parts.extend(
                populator.populate_cell(
                    cell=hood_cell,
                    group=group_name,
                    cabinet_type=cabinet_type,
                    counter_height=counter_height,
                    audit_items=audit_items,
                )
            )
            continue

        run_parts, run_cells = shell_builder.build_run_shell(
            run_id=run_id,
            group=group_name,
            tier=tier_name,
            placements=run,
            carcass_d=carcass_d,
            run_z0=z0,
            run_z1=z1,
            use_top_rails=use_top_rails,
            plinth_h=plinth_h,
            plinth_recess=plinth_recess,
            top_filler_h=top_filler_h,
            plinth_front_y=depth if plinth_flush_to_door else None,
            side_to_floor=side_to_floor,
            double_plinth_front=double_plinth_front,
            top_finger_stop_h=top_finger_stop_h,
            add_wall_cleats=add_wall_cleats,
            wall_cleat_h=wall_cleat_h,
            omit_bottom_with_60mm_rails=omit_bottom_with_60mm_rails,
            add_front_joint_blocker_60=add_front_joint_blocker_60,
        )
        all_parts.extend(run_parts)
        for cell in run_cells:
            all_cells.append(cell)
            all_parts.extend(
                populator.populate_cell(
                    cell=cell,
                    group=group_name,
                    cabinet_type=cabinet_type,
                    counter_height=counter_height,
                    audit_items=audit_items,
                )
            )

    return all_parts, all_cells


def _apply_flush_outer_end_panels(
    parts_list: List[PartIR],
    groups: Sequence[str],
    end_sides: Sequence[str],
    board_t: float,
    door_gap: float,
    z_bottom_override: Optional[float] = None,
    z_top_override: Optional[float] = None,
) -> None:
    """Biến hồi ngoài cùng (trái/phải) thành 'Hồi phủ nguyên tấm' (MDF_CANH, sâu bằng mặt cánh, kéo kịch dưới-trên).

    - Gộp các hồi đứng chồng tầng + hồi phào nóc ở đúng mép ngoài thành 1 tấm nguyên khối.
    - Thu gọn nhẹ mép cánh / mặt ngăn kéo / phào nóc tiếp giáp để lọt trong lòng hồi phủ -> 0 va chạm AABB.
    """
    group_set = set(groups)
    eps = 1.5

    for side in end_sides:
        role_target = "SIDE_LEFT" if side == "LEFT" else "SIDE_RIGHT"
        filler_side_suffix = "_TOP_FILLER_SIDE_L" if side == "LEFT" else "_TOP_FILLER_SIDE_R"
        side_candidates = [
            p for p in parts_list
            if p.group in group_set and p.role == role_target and p.geom_type == "BOX"
        ]
        if not side_candidates:
            continue

        edge_x = (
            min(p.origin.x for p in side_candidates)
            if side == "LEFT"
            else max(p.origin.x for p in side_candidates)
        )
        matched = [
            p for p in parts_list
            if p.group in group_set
            and p.geom_type == "BOX"
            and abs(p.origin.x - edge_x) <= eps
            and (p.role == role_target or p.id.endswith(filler_side_suffix))
        ]
        if not matched:
            continue

        # Chỉ gộp nếu các hồi cùng chiều sâu (chênh <= 2mm)
        max_carcass_d = max(p.size.d for p in matched if p.role == role_target)
        same_depth = [
            p for p in matched
            if p.id.endswith(filler_side_suffix) or abs(p.size.d - max_carcass_d) <= 2.0
        ]
        if not same_depth:
            continue

        z0_min = min(p.origin.z for p in same_depth)
        z1_max = max(p.origin.z + p.size.h for p in same_depth)
        if z_bottom_override is not None:
            z0_min = min(z0_min, float(z_bottom_override))
        if z_top_override is not None:
            z1_max = max(z1_max, float(z_top_override))

        full_d = round(max_carcass_d + door_gap + board_t, 2)
        keeper = next((p for p in same_depth if p.role == role_target), same_depth[0])
        keeper.origin.z = round(z0_min, 2)
        keeper.size.h = round(z1_max - z0_min, 2)
        keeper.size.d = full_d
        keeper.material_group = "MDF_CANH"

        to_remove = {id(p) for p in same_depth if p is not keeper}
        # Nếu hồi phủ kéo xuống sàn Z=0, loại bỏ xương chân (PLINTH_BRACE) trùng vị trí x ở mép ngoài
        if keeper.origin.z <= 1.0:
            for p in parts_list:
                if (
                    p is not keeper
                    and p.group in group_set
                    and p.role == "PLINTH"
                    and "_PLINTH_BRACE_" in p.id
                    and abs(p.origin.x - edge_x) <= eps
                ):
                    to_remove.add(id(p))
        if to_remove:
            parts_list[:] = [p for p in parts_list if id(p) not in to_remove]

        # Thu gọn mép ngoài của cánh / mặt ngăn kéo / phào nóc để lọt trong lòng hồi phủ (0 va chạm)
        panel_x0 = keeper.origin.x
        panel_x1 = keeper.origin.x + keeper.size.w
        panel_z0 = keeper.origin.z
        panel_z1 = keeper.origin.z + keeper.size.h
        panel_y1 = keeper.origin.y + keeper.size.d

        trim_roles = {"DOOR_WOOD", "DOOR_BEVELED_45", "DRAWER_FRONT", "OUTER_DRAWER_BOX", "FRONT_APRON", "TOP_FILLER", "PLINTH"}
        for p in parts_list:
            if p is keeper or p.group not in group_set or p.role not in trim_roles:
                continue
            # Kiểm tra chồng lấn theo Z và Y
            if (p.origin.z + p.size.h) <= panel_z0 + 0.05 or p.origin.z >= panel_z1 - 0.05:
                continue
            if p.origin.y >= panel_y1 - 0.05 or (p.origin.y + p.size.d) <= keeper.origin.y + 0.05:
                continue

            is_door = p.role in {"DOOR_WOOD", "DOOR_BEVELED_45", "DRAWER_FRONT", "OUTER_DRAWER_BOX", "FRONT_APRON"}
            clearance = door_gap if is_door else 0.0
            if side == "LEFT":
                min_allowed_x = panel_x1 + clearance
                if p.origin.x < min_allowed_x - 0.05 and (p.origin.x + p.size.w) > min_allowed_x + 20.0:
                    shift = min_allowed_x - p.origin.x
                    p.origin.x = round(min_allowed_x, 2)
                    p.size.w = round(p.size.w - shift, 2)
                    if p.geom_type == "EXTRUDED_POLY" and p.thickness is not None:
                        p.thickness = round(p.thickness - shift, 2)
            else:
                max_allowed_x = panel_x0 - clearance
                if (p.origin.x + p.size.w) > max_allowed_x + 0.05 and p.origin.x < max_allowed_x - 20.0:
                    new_w = max_allowed_x - p.origin.x
                    p.size.w = round(new_w, 2)
                    if p.geom_type == "EXTRUDED_POLY" and p.thickness is not None:
                        p.thickness = round(new_w, 2)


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


def compile_universal(
    spec: CabinetSpec,
    base_dir: Optional[Path] = None,
) -> CompiledCabinet:
    """Biên dịch `CabinetSpec` qua lõi Universal Shell + Cell Engine + Zero-Overlap AABB Gate."""
    params = resolve_cabinet_params(spec, base_dir=base_dir)
    board_t = float(params.get("board_thickness", 17.0))
    back_t = float(params.get("back_panel_thickness", 8.0))
    back_recess = float(params.get("back_panel_recess", 10.0))
    door_gap = float(params.get("door_gap", 2.0))
    finger_gap = float(params.get("drawer_finger_gap", 25.0))
    stone_t_cfg = float(params.get("stone_thickness", 20.0))
    stone_apron_cfg = float(params.get("stone_apron_height", 0.0))
    door_drop_below_apron_cfg = float(params.get("door_drop_below_apron", 0.0))
    if spec.cabinet_type == "kitchen" and stone_apron_cfg > stone_t_cfg and door_drop_below_apron_cfg > 0.0:
        base_door_top_drop = (stone_apron_cfg - stone_t_cfg) + door_drop_below_apron_cfg
    else:
        base_door_top_drop = finger_gap
    plinth_step = float(params.get("plinth_brace_max_step_mm", 500.0))

    shell_builder = ShellBuilder(
        board_t=board_t,
        back_t=back_t,
        back_recess=back_recess,
        plinth_brace_step=plinth_step,
        door_gap=door_gap,
    )
    populator = CellPopulator(
        board_t=board_t,
        back_t=back_t,
        door_gap=door_gap,
        finger_gap=finger_gap,
        base_door_top_drop=base_door_top_drop,
        door_stop=50.0,
        anti_warp_h=float(params.get("anti_warp_door_height_threshold", 2000.0)),
        kitchen_handle_mode=str(spec.overrides.kitchen_handle_mode or "HANDLELESS"),
        include_3d_appliances=bool(spec.overrides.include_3d_appliances),
    )

    parts: List[PartIR] = []
    mep_points: List[MepPoint] = []
    audit_items: List[AuditItem] = []
    elevation_cells: List[Dict[str, Any]] = []

    seg0 = spec.placement.segments[0]
    total_w = float(seg0.length)
    ceiling_h = float(spec.ceiling_height)

    base_mods = [m for m in spec.modules if m.tier in ("BASE", "FULL")]
    upper_mods = [m for m in spec.modules if m.tier == "UPPER"]

    if spec.cabinet_type == "kitchen":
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

    elif spec.cabinet_type == "wardrobe":
        plinth_h = float(params.get("plinth_height", 80.0))
        top_filler_h = float(params.get("top_filler", 50.0))
        upper_h = float(params.get("upper_cabinet_height", 500.0)) if upper_mods else 0.0
        total_h = float(spec.overrides.total_height or ceiling_h)
        lower_z0 = plinth_h
        lower_z1 = total_h - top_filler_h - upper_h

        base_parts, base_cells = _compile_tier(
            tier_name="BASE",
            group_name="WARDROBE_LOWER",
            modules=base_mods,
            depth=float(seg0.base_depth),
            z0=lower_z0,
            z1=lower_z1,
            cabinet_type="wardrobe",
            use_top_rails=False,
            plinth_h=plinth_h,
            plinth_recess=0.0,
            top_filler_h=0.0 if upper_mods else top_filler_h,
            counter_height=None,
            shell_builder=shell_builder,
            populator=populator,
            audit_items=audit_items,
            base_dir=base_dir,
        )
        parts.extend(base_parts)

        upper_cells = []
        if upper_mods:
            upper_z0 = lower_z1
            upper_z1 = total_h - top_filler_h
            upper_parts, upper_cells = _compile_tier(
                tier_name="UPPER",
                group_name="WARDROBE_UPPER",
                modules=upper_mods,
                depth=float(seg0.upper_depth),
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
                omit_bottom_with_60mm_rails=True,
            )
            parts.extend(upper_parts)

        # Hồi phủ ngoài cùng nguyên tấm kéo kịch sàn Z=0 lên trần cho Tủ Áo
        _apply_flush_outer_end_panels(
            parts,
            groups=["WARDROBE_LOWER", "WARDROBE_UPPER"],
            end_sides=["LEFT", "RIGHT"],
            board_t=board_t,
            door_gap=door_gap,
            z_bottom_override=0.0,
            z_top_override=total_h,
        )

        for c in base_cells + upper_cells:
            elevation_cells.append(
                {
                    "module_id": c.module_id,
                    "tier": c.tier,
                    "role": c.role,
                    "x0": round(c.module_x0, 2),
                    "x1": round(c.module_x1, 2),
                    "center_x": round(c.center_x, 2),
                    "inner_w": round(c.inner_w, 2),
                    "hardware_code": c.module.hardware_code if c.module else None,
                }
            )

    elif spec.cabinet_type == "tv_unit":
        base_z = float(spec.placement.base_z if spec.placement.base_z > 0 else 220.0)
        tv_unit_h = float(spec.overrides.counter_height or 320.0)
        tv_unit_d = float(seg0.base_depth or 380.0)
        extra_ov = spec.overrides.model_extra or {}
        include_wall_panel = bool(extra_ov.get("include_wall_panel", True))

        y_offset = 0.0
        if include_wall_panel:
            # Tấm vách ốp MDF 17mm phía sau TV (y in [0, 17]), toàn bộ kệ & TV dịch ra +17mm -> 0 va chạm
            parts.append(
                _make_box(
                    part_id="TV_WALL_PANEL",
                    module_id=None,
                    group="TV_WALL",
                    role="WALL_PANEL",
                    material_group="MDF_CANH",
                    x=0.0,
                    y=0.0,
                    z=0.0,
                    w=total_w,
                    d=board_t,
                    h=ceiling_h,
                )
            )
            y_offset = board_t

        base_parts, base_cells = _compile_tier(
            tier_name="BASE",
            group_name="TV_CONSOLE",
            modules=base_mods,
            depth=tv_unit_d,
            z0=base_z,
            z1=base_z + tv_unit_h,
            cabinet_type="tv_unit",
            use_top_rails=False,
            plinth_h=0.0,
            plinth_recess=0.0,
            top_filler_h=0.0,
            counter_height=None,
            shell_builder=shell_builder,
            populator=populator,
            audit_items=audit_items,
            base_dir=base_dir,
        )
        if y_offset > 0.0:
            for pt in base_parts:
                _transform_part_to_segment(pt, (0.0, 0.0), 0.0, y_offset=y_offset)
        parts.extend(base_parts)

        # Thanh đèn LED hắt gầm kệ TV treo (layer ABF_LED7, is_board=False)
        if spec.overrides.include_3d_appliances and total_w > 200.0:
            parts.append(
                _make_box(
                    part_id="TV_LED_UNDER_CONSOLE",
                    module_id=None,
                    group="TV_CONSOLE",
                    role="LED_STRIP_UNDER",
                    material_group="LED_GAM_TU",
                    x=40.0,
                    y=y_offset + max(30.0, tv_unit_d * 0.45),
                    z=base_z - 7.0,
                    w=total_w - 80.0,
                    d=14.0,
                    h=7.0,
                )
            )

        # Khối TV & Soundbar gắn tag 9. Phu kien & is_board=False
        for umod in upper_mods:
            role_u = str(umod.role or "").strip().upper()
            cat_item = get_item_by_code(umod.hardware_code, base_dir=base_dir) if umod.hardware_code else None
            rules = cat_item.carcass_rules if cat_item is not None else {}
            cx = float(umod.module_overrides.get("center_x", total_w * 0.5))

            if role_u == "TV":
                ow = float(rules.get("outer_w", umod.width or 1450.0))
                oh = float(rules.get("outer_h", 835.0))
                od = float(rules.get("outer_d", 65.0))
                cz = float(umod.module_overrides.get("center_z", 1100.0))
                tv_z0 = max(base_z + tv_unit_h + 120.0, cz - 0.5 * oh)
                parts.append(
                    _make_box(
                        part_id=f"{umod.id}_TV_FRAME",
                        module_id=umod.id,
                        group="TV_WALL",
                        role="TV",
                        material_group="NHOM_KHUNG",
                        x=cx - 0.5 * ow,
                        y=y_offset + 20.0,
                        z=tv_z0,
                        w=ow,
                        d=od,
                        h=oh,
                    )
                )
                elevation_cells.append(
                    {
                        "module_id": umod.id,
                        "tier": "UPPER",
                        "role": "TV",
                        "x0": round(cx - 0.5 * ow, 2),
                        "x1": round(cx + 0.5 * ow, 2),
                        "center_x": round(cx, 2),
                        "inner_w": round(ow, 2),
                        "hardware_code": umod.hardware_code,
                    }
                )
            elif role_u == "SOUNDBAR":
                ow = float(rules.get("outer_w", umod.width or 1000.0))
                od = float(rules.get("outer_d", 100.0))
                oh = float(rules.get("outer_h", 70.0))
                parts.append(
                    _make_box(
                        part_id=f"{umod.id}_SOUNDBAR",
                        module_id=umod.id,
                        group="TV_WALL",
                        role="SOUNDBAR",
                        material_group="INOX_PHU_KIEN",
                        x=cx - 0.5 * ow,
                        y=y_offset + max(40.0, tv_unit_d * 0.4),
                        z=base_z + tv_unit_h + 2.0,
                        w=ow,
                        d=od,
                        h=oh,
                    )
                )
                elevation_cells.append(
                    {
                        "module_id": umod.id,
                        "tier": "UPPER",
                        "role": "SOUNDBAR",
                        "x0": round(cx - 0.5 * ow, 2),
                        "x1": round(cx + 0.5 * ow, 2),
                        "center_x": round(cx, 2),
                        "inner_w": round(ow, 2),
                        "hardware_code": umod.hardware_code,
                    }
                )

        mep_points.append(
            MepPoint(
                type="DIEN",
                code="O_CAM_TV_HDMI",
                x=round(total_w * 0.5, 2),
                y=0.0,
                elevation_z=1050.0,
                ref_z="FLOOR",
                label="Ổ cắm nguồn TV & ống luồn dây HDMI",
            )
        )

        for c in base_cells:
            elevation_cells.append(
                {
                    "module_id": c.module_id,
                    "tier": c.tier,
                    "role": c.role,
                    "x0": round(c.module_x0, 2),
                    "x1": round(c.module_x1, 2),
                    "center_x": round(c.center_x, 2),
                    "inner_w": round(c.inner_w, 2),
                    "hardware_code": c.module.hardware_code if c.module else None,
                }
            )

    elif spec.cabinet_type == "vanity":
        base_z = float(spec.placement.base_z if spec.placement.base_z > 0 else 280.0)
        vanity_d = float(seg0.base_depth or 500.0)
        stone_t = float(params.get("stone_thickness", 20.0))
        stone_overhang = float(params.get("stone_front_overhang", 15.0))
        counter_h = float(spec.overrides.counter_height or (base_z + 520.0 + stone_t))
        vanity_z0 = base_z
        vanity_z1 = counter_h - stone_t

        # Bắt buộc 100% thùng tủ Lavabo bằng nhựa chống ẩm WPB_THUNG (Nhua WPB 17mm)
        base_parts, base_cells = _compile_tier(
            tier_name="BASE",
            group_name="VANITY_BASE",
            modules=base_mods,
            depth=vanity_d,
            z0=vanity_z0,
            z1=vanity_z1,
            cabinet_type="vanity",
            use_top_rails=True,
            plinth_h=0.0,
            plinth_recess=0.0,
            top_filler_h=0.0,
            counter_height=counter_h,
            shell_builder=shell_builder,
            populator=populator,
            audit_items=audit_items,
            base_dir=base_dir,
            force_material_group="WPB_THUNG",
        )
        parts.extend(base_parts)

        # Thanh đèn LED hắt gầm tủ Lavabo treo (layer ABF_LED7, is_board=False)
        if spec.overrides.include_3d_appliances and total_w > 200.0:
            parts.append(
                _make_box(
                    part_id="VANITY_LED_UNDER",
                    module_id=None,
                    group="VANITY_BASE",
                    role="LED_STRIP_UNDER",
                    material_group="LED_GAM_TU",
                    x=30.0,
                    y=max(30.0, vanity_d * 0.45),
                    z=vanity_z0 - 7.0,
                    w=total_w - 60.0,
                    d=14.0,
                    h=7.0,
                )
            )

        stone_parts, stone_mep = _build_countertop_and_backsplash(
            total_w=total_w,
            base_depth=vanity_d,
            counter_h=counter_h,
            stone_t=stone_t,
            stone_overhang=stone_overhang,
            backsplash_h=0.0,
            base_cells=base_cells,
            id_prefix="VANITY",
            include_backsplash=False,
        )
        parts.extend(stone_parts)
        mep_points.extend(stone_mep)

        # Tìm tâm khoang chậu rửa để khóa trùng tim gương LED
        basin_cell = next((c for c in base_cells if c.role == "VANITY_BASIN"), None)
        basin_cx = basin_cell.center_x if basin_cell is not None else total_w * 0.5

        for umod in upper_mods:
            role_u = str(umod.role or "").strip().upper()
            if role_u == "LED_MIRROR":
                cat_item = get_item_by_code(umod.hardware_code, base_dir=base_dir) if umod.hardware_code else None
                rules = cat_item.carcass_rules if cat_item is not None else {}
                mw = float(rules.get("outer_w", umod.width or 800.0))
                mh = float(rules.get("outer_h", 700.0))
                mz0 = counter_h + 230.0
                parts.append(
                    _make_box(
                        part_id=f"{umod.id}_MIRROR",
                        module_id=umod.id,
                        group="VANITY_UPPER",
                        role="LED_MIRROR",
                        material_group="CANH_KINH",
                        x=basin_cx - 0.5 * mw,
                        y=0.0,
                        z=mz0,
                        w=mw,
                        d=35.0,
                        h=mh,
                    )
                )
                mep_points.append(
                    MepPoint(
                        type="DIEN",
                        code="NGUON_GUONG_LED",
                        x=round(basin_cx, 2),
                        y=0.0,
                        elevation_z=round(mz0 + 0.5 * mh, 2),
                        ref_z="FLOOR",
                        label=f"Nguồn điện gương LED ({umod.id})",
                    )
                )
                elevation_cells.append(
                    {
                        "module_id": umod.id,
                        "tier": "UPPER",
                        "role": "LED_MIRROR",
                        "x0": round(basin_cx - 0.5 * mw, 2),
                        "x1": round(basin_cx + 0.5 * mw, 2),
                        "center_x": round(basin_cx, 2),
                        "inner_w": round(mw, 2),
                        "hardware_code": umod.hardware_code,
                    }
                )

        for c in base_cells:
            elevation_cells.append(
                {
                    "module_id": c.module_id,
                    "tier": c.tier,
                    "role": c.role,
                    "x0": round(c.module_x0, 2),
                    "x1": round(c.module_x1, 2),
                    "center_x": round(c.center_x, 2),
                    "inner_w": round(c.inner_w, 2),
                    "hardware_code": c.module.hardware_code if c.module else None,
                }
            )
    else:
        raise ValueError(
            f"Hệ tủ không hỗ trợ: {spec.cabinet_type!r} (chỉ hỗ trợ 'kitchen', 'wardrobe', 'tv_unit', 'vanity')."
        )

    # Cổng chống va chạm 3D Zero-Overlap AABB Gate
    overlaps = check_aabb_overlaps(parts, eps=0.1)
    for ov in overlaps:
        audit_items.append(
            AuditItem(
                code="AABB_OVERLAP:ENGINE",
                level="BLOCK",
                module_id=None,
                message=ov,
            )
        )

    # Tổng hợp trạng thái AuditReport
    if any(it.level == "BLOCK" for it in audit_items):
        status = "BLOCK"
    elif any(it.level == "CONFIRM_REQUIRED" for it in audit_items):
        status = "CONFIRM_REQUIRED"
    elif any(it.level == "WARN" for it in audit_items):
        status = "WARN"
    else:
        status = "OK"

    return CompiledCabinet(
        moc_cabinet_id=spec.moc_cabinet_id,
        schema_version=spec.schema_version,
        ceiling_height=ceiling_h,
        world_transform=spec.placement.world_transform,
        parts=parts,
        mep_points=mep_points,
        audit_report=AuditReport(status=status, items=audit_items),
        summary_2d=Summary2D(
            plan_2d={"total_width": total_w, "cabinet_type": spec.cabinet_type},
            elevations=elevation_cells,
        ),
    )
