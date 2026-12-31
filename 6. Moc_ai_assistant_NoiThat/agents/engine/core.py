"""Lõi dựng tủ dùng chung MỘC v6 — Primitives, AABB Gate, DividerPlanner, ShellBuilder & Tier Compiler."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Set, Tuple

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

if TYPE_CHECKING:
    from agents.engine.cell_populator import CellPopulator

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
    "HARDWARE_TROUSER_RACK",
    "LED_STRIP_UNDER",
    "LED_STRIP_VERTICAL",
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
                    # Thanh đỡ ngang 60mm ngay sau thanh chặn đứng mặt trước (chuẩn Tủ Áo sx T2 aTruong __88)
                    sup_d = 60.0
                    sup_y = carcass_d - t - sup_d
                    if group == "WARDROBE_UPPER" and sup_y > cleat_y + t + 5.0:
                        parts.append(
                            _make_box(
                                part_id=f"{c.module_id}_JOINT_SUPPORT_FRONT_60",
                                module_id=c.module_id,
                                group=group,
                                role="JOINT_SUPPORT_60",
                                material_group=c.material_group,
                                x=c.x0,
                                y=sup_y,
                                z=run_z0,
                                w=c.inner_w,
                                d=sup_d,
                                h=t,
                            )
                        )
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

        trim_roles = {
            "DOOR_WOOD",
            "DOOR_BEVELED_45",
            "DOOR_GLASS",
            "DOOR_GLASS_FRAME",
            "DOOR_GLASS_FRAME_ALU",
            "DOOR_GLASS_FRAME_WOOD",
            "DRAWER_FRONT",
            "OUTER_DRAWER_BOX",
            "FRONT_APRON",
            "TOP_FILLER",
            "PLINTH",
        }
        for p in parts_list:
            if p is keeper or p.group not in group_set or p.role not in trim_roles:
                continue
            # Kiểm tra chồng lấn theo Z và Y
            if (p.origin.z + p.size.h) <= panel_z0 + 0.05 or p.origin.z >= panel_z1 - 0.05:
                continue
            if p.origin.y >= panel_y1 - 0.05 or (p.origin.y + p.size.d) <= keeper.origin.y + 0.05:
                continue

            is_door = p.role in {
                "DOOR_WOOD",
                "DOOR_BEVELED_45",
                "DOOR_GLASS",
                "DOOR_GLASS_FRAME",
                "DOOR_GLASS_FRAME_ALU",
                "DOOR_GLASS_FRAME_WOOD",
                "DRAWER_FRONT",
                "OUTER_DRAWER_BOX",
                "FRONT_APRON",
            }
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



@dataclass
class CompileContext:
    """Ngữ cảnh biên dịch dùng chung truyền từ compile_universal sang từng hệ tủ."""

    spec: CabinetSpec
    params: Dict[str, Any]
    base_dir: Optional[Path]
    board_t: float
    back_t: float
    back_recess: float
    door_gap: float
    finger_gap: float
    stone_t_cfg: float
    stone_apron_cfg: float
    door_drop_below_apron_cfg: float
    base_door_top_drop: float
    shell_builder: ShellBuilder
    populator: "CellPopulator"
    parts: List[PartIR]
    mep_points: List[MepPoint]
    audit_items: List[AuditItem]
    elevation_cells: List[Dict[str, Any]]
    seg0: Any
    total_w: float
    ceiling_h: float
    base_mods: List[ModuleSpec]
    upper_mods: List[ModuleSpec]
