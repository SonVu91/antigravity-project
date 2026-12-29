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
    "HARDWARE_DISH_RACK",
    "HARDWARE_POT_RACK",
    "HARDWARE_CORNER_RACK",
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
    ) -> Tuple[List[PartIR], List[Cell]]:
        """Tạo vách ngăn chung 17mm và danh sách `Cell` lọt lòng cho 1 dải thùng liên tục."""
        t = self.board_t
        y_inner_0 = self.back_recess + self.back_t
        z_inner_0 = run_z0 + t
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
    ) -> None:
        self.board_t = float(board_t)
        self.back_t = float(back_t)
        self.back_recess = float(back_recess)
        self.plinth_brace_step = float(plinth_brace_step)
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
    ) -> Tuple[List[PartIR], List[Cell]]:
        """Dựng toàn bộ vỏ + vách ngăn chung + hậu + chân đế/phào rỗng cho 1 dải thùng."""
        t = self.board_t
        run_x0 = placements[0].x0
        run_x1 = placements[-1].x1
        run_w = run_x1 - run_x0
        run_h = run_z1 - run_z0
        mat = placements[0].material_group
        first_mod_id = placements[0].module.id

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
                z=run_z0,
                w=t,
                d=carcass_d,
                h=run_h,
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
                z=run_z0,
                w=t,
                d=carcass_d,
                h=run_h,
            )
        )

        inner_span_w = run_w - 2.0 * t

        # 2. Đáy thùng (17mm, lọt giữa 2 hồi)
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

        # 3. Nóc thùng hoặc 2 thanh giằng đỉnh 80x17mm (bếp dưới)
        if use_top_rails:
            rail_d = min(80.0, carcass_d * 0.25)
            parts.append(
                _make_box(
                    part_id=f"{run_id}_TOP_RAIL_BACK",
                    module_id=first_mod_id,
                    group=group,
                    role="TOP_RAIL_BACK",
                    material_group=mat,
                    x=run_x0 + t,
                    y=0.0,
                    z=run_z1 - t,
                    w=inner_span_w,
                    d=rail_d,
                    h=t,
                )
            )
            parts.append(
                _make_box(
                    part_id=f"{run_id}_TOP_RAIL_FRONT",
                    module_id=first_mod_id,
                    group=group,
                    role="TOP_RAIL_FRONT",
                    material_group=mat,
                    x=run_x0 + t,
                    y=carcass_d - rail_d,
                    z=run_z1 - t,
                    w=inner_span_w,
                    d=rail_d,
                    h=t,
                )
            )
        else:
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
        )
        parts.extend(div_parts)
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
    ) -> List[PartIR]:
        t = self.board_t
        w = x1 - x0
        front_y = max(carcass_d - plinth_recess, 2.0 * t + 20.0)
        parts: List[PartIR] = [
            _make_box(
                part_id=f"{run_id}_PLINTH_FRONT",
                module_id=None,
                group=group,
                role="PLINTH",
                material_group=material_group,
                x=x0,
                y=front_y - t,
                z=0.0,
                w=w,
                d=t,
                h=plinth_h,
            ),
            _make_box(
                part_id=f"{run_id}_PLINTH_BACK",
                module_id=None,
                group=group,
                role="PLINTH",
                material_group=material_group,
                x=x0,
                y=0.0,
                z=0.0,
                w=w,
                d=t,
                h=plinth_h,
            ),
        ]
        brace_d = front_y - 2.0 * t
        if brace_d > 10.0 and w >= 2.0 * t:
            num_spans = max(1, int(math.ceil((w - t) / self.plinth_brace_step)))
            step = (w - t) / num_spans
            for i in range(num_spans + 1):
                bx = x0 + i * step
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
    ) -> List[PartIR]:
        """Phào nóc kịch trần đóng kín 4 mặt (trước + sau + 2 đầu hồi 17mm), không lộ khung lưới thô."""
        t = self.board_t
        w = x1 - x0
        parts: List[PartIR] = [
            _make_box(
                part_id=f"{run_id}_TOP_FILLER_FRONT",
                module_id=None,
                group=group,
                role="TOP_FILLER",
                material_group=material_group,
                x=x0,
                y=carcass_d - t,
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
        side_d = carcass_d - 2.0 * t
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
        add_handles: Optional[bool] = None,
        bevel_edge: str = "TOP",
        top_finger_gap: float = 0.0,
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
        if bottom_overhang > 0.0:
            dz0 = cell.run_z0 - float(bottom_overhang)
            door_h = (cell.run_z1 - gap) - dz0
        else:
            top_clear = max(gap, float(top_finger_gap)) if top_finger_gap > 0.0 else gap
            dz0 = cell.run_z0 + gap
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
            hood_d = max(160.0, cell.inner_d - 10.0)
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_HOOD_BODY", cell.module_id, group,
                    "APPLIANCE_HOOD", "THIET_BI_INOX",
                    cell.x0 + 5.0, cell.y0 + 5.0, cell.z0 + 4.0, hood_w, hood_d, 175.0,
                )
            )
            parts.append(
                _make_box(
                    f"{cell.module_id}_APPL_HOOD_VISOR", cell.module_id, group,
                    "APPLIANCE_HOOD", "THIET_BI_DEN",
                    cell.x0 + 5.0, cell.y0 + hood_d, cell.z0 + 4.0, hood_w, 28.0, 42.0,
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
            # - UPPER: cánh phẳng thò đáy 20mm (móc tay & che LED gầm)
            # - CEILING / TALL_OVER: cánh phẳng nhấn mở
            is_upper = cell.tier == "UPPER"
            is_ceiling = cell.tier in ("CEILING", "TALL_OVER")
            is_base = cell.tier == "BASE"
            door_beveled = handleless and is_base
            base_finger_gap = self.base_door_top_drop if is_base else 0.0
            door_overhang = 20.0 if (handleless and is_upper) else 0.0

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
                        top_finger_gap=base_finger_gap,
                    )
                )
                parts.extend(self._build_kitchen_cell_appliances(cell, group=group, counter_height=counter_height))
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
            parts.extend(
                self.add_doors(
                    cell,
                    count=default_doors,
                    group=group,
                    beveled_45=door_beveled,
                    audit_items=audit_items,
                    bottom_overhang=door_overhang,
                    add_handles=add_handles,
                    top_finger_gap=base_finger_gap,
                )
            )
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
                # Khoang kịch trần: không đợt giữa (để vali/chăn màn), cánh vát 45° cạnh dưới
                parts.extend(
                    self.add_doors(
                        cell,
                        count=default_doors,
                        group=group,
                        beveled_45=True,
                        audit_items=audit_items,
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
) -> List[List[_ModulePlacement]]:
    """Gom dãy khoang theo trục X thành các dải thùng liên tục (tách riêng khi separate_carcass hoặc floor_cavity)."""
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
            or role_u == "SINK"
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
            if current_run and current_run[-1].material_group != mat_group:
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
) -> Tuple[List[PartIR], List[Cell]]:
    t = shell_builder.board_t
    door_gap = populator.door_gap
    carcass_d = depth - t - door_gap
    runs = _group_into_runs(
        modules,
        base_dir=base_dir,
        start_x=start_x,
        force_material_group=force_material_group,
    )
    all_parts: List[PartIR] = []
    all_cells: List[Cell] = []

    for run_idx, run in enumerate(runs, start=1):
        run_id = f"{run_prefix}{tier_name}_RUN_{run_idx}"
        if len(run) == 1 and run[0].floor_cavity:
            pl = run[0]
            role_u = str(pl.module.role or "").strip().upper()
            cav_x0 = pl.x0
            # Nếu máy rửa bát nằm ở biên ngoài cùng bên trái (x0 == 0) và có dư >= 615mm: thêm hồi đỡ đá 17mm
            if role_u == "DISHWASHER" and pl.x0 <= 1e-3 and (pl.x1 - pl.x0) >= 615.0:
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
        plinth_recess = float(params.get("plinth_recess", 50.0))
        backsplash_h = float(params.get("backsplash_height", 620.0))
        top_filler_h = float(params.get("top_filler", 50.0))
        cf_base = float(
            spec.overrides.corner_filler_base
            if spec.overrides.corner_filler_base is not None
            else 60.0
        )
        cf_upper = float(
            spec.overrides.corner_filler_upper
            if spec.overrides.corner_filler_upper is not None
            else 40.0
        )

        is_l_shape = (
            spec.placement.shape == "L_SHAPE"
            and len(spec.placement.segments) >= 2
            and len(spec.placement.wall_polyline) >= 3
        )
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
            if is_l_shape and seg_idx > 0:
                prev_seg = spec.placement.segments[seg_idx - 1]
                prev_ceil_d = (
                    float(raw_ceil_d)
                    if (raw_ceil_d is not None and float(raw_ceil_d) > 0.0)
                    else float(params.get("upper_t2_depth", prev_seg.base_depth))
                )
                cf_ceil = cf_base if seg_ceil_d > float(seg.upper_depth) + 10.0 else cf_upper
                base_start_x = float(prev_seg.base_depth) + cf_base
                upper_start_x = float(prev_seg.upper_depth) + cf_upper
                ceiling_start_x = prev_ceil_d + cf_ceil
            else:
                prev_ceil_d = seg_ceil_d
                cf_ceil = cf_upper
                base_start_x = 0.0
                upper_start_x = 0.0
                ceiling_start_x = 0.0

            seg_parts: List[PartIR] = []
            seg_mep: List[MepPoint] = []
            seg_base_cells: List[Cell] = []
            seg_upper_cells: List[Cell] = []

            # Tấm nẹp góc chữ L (CORNER_FILLER dày 17mm) cho nhánh 2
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
                            y=carcass_d_b + door_gap,
                            z=base_z0,
                            w=cf_base,
                            d=board_t,
                            h=base_z1 - base_z0,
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
                            y=carcass_d_u + door_gap,
                            z=upper_z0,
                            w=cf_upper,
                            d=board_t,
                            h=upper_z1 - upper_z0,
                        )
                    )
                if enable_ceiling_tier and cf_ceil > 0.0 and seg_upper:
                    carcass_d_c = seg_ceil_d - board_t - door_gap
                    seg_parts.append(
                        _make_box(
                            part_id=f"{seg_prefix}CORNER_FILLER_CEILING",
                            module_id=None,
                            group="KITCHEN_CEILING",
                            role="CORNER_FILLER",
                            material_group="MDF_CANH",
                            x=prev_ceil_d,
                            y=carcass_d_c + door_gap,
                            z=ceiling_z0,
                            w=cf_ceil,
                            d=board_t,
                            h=ceiling_z1 - ceiling_z0,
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
                        # Khối bao tủ lạnh chuẩn xưởng: 2 hồi bao kịch trần 17mm + tủ trên tủ lạnh kẹp giữa + phào nóc
                        cat_item = get_item_by_code(mod.hardware_code, base_dir=base_dir) if mod.hardware_code else None
                        fridge_h = float(cat_item.inner_h_min) if cat_item is not None else 1850.0
                        encl_d = max(float(seg.base_depth), seg_ceil_d if enable_ceiling_tier else float(seg.base_depth))
                        encl_carcass_d = encl_d - board_t - door_gap
                        inner_x0 = tall_x0 + board_t
                        inner_x1 = tall_x0 + tall_w - board_t
                        inner_w = max(200.0, inner_x1 - inner_x0)

                        # 2 tấm hồi bao tủ lạnh chạy suốt từ sàn (Z=0) lên đỉnh tủ kịch trần (top_z_limit)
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
                                d=encl_carcass_d,
                                h=top_z_limit,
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
                                d=encl_carcass_d,
                                h=top_z_limit,
                            )
                        )
                        if top_filler_h > 0.0:
                            seg_parts.extend(
                                shell_builder._build_hollow_top_filler(
                                    run_id=f"{seg_prefix}{mod.id}_TOP",
                                    group="KITCHEN_TALL",
                                    x0=tall_x0,
                                    x1=tall_x0 + tall_w,
                                    carcass_d=encl_carcass_d,
                                    z0=top_z_limit,
                                    filler_h=top_filler_h,
                                    material_group=mod.door_material or "MDF_CANH",
                                )
                            )

                        fridge_cell = Cell(
                            module_id=mod.id,
                            role="FRIDGE",
                            tier="TALL",
                            x0=inner_x0,
                            x1=inner_x1,
                            y0=0.0,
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
                        # Khối 3D Tủ lạnh minh họa (layer 9. Phu kien, is_board=False)
                        if spec.overrides.include_3d_appliances:
                            fr_w = max(200.0, inner_w - 40.0)
                            fr_d = max(450.0, encl_carcass_d - 20.0)
                            fr_h = max(1200.0, fridge_h - 40.0)
                            fr_x0 = inner_x0 + 20.0
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_APPL_FRIDGE_BODY", mod.id, "KITCHEN_TALL",
                                    "APPLIANCE_FRIDGE", "THIET_BI_TU_LANH",
                                    fr_x0, 20.0, 0.0, fr_w, fr_d - 28.0, fr_h,
                                )
                            )
                            # Cánh tủ lạnh trên & dưới
                            split_z = round(fr_h * 0.36, 1)
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_APPL_FRIDGE_DOOR_BOT", mod.id, "KITCHEN_TALL",
                                    "APPLIANCE_FRIDGE", "THIET_BI_TU_LANH",
                                    fr_x0 + 2.0, 20.0 + fr_d - 26.0, 8.0, fr_w - 4.0, 26.0, split_z - 14.0,
                                )
                            )
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_APPL_FRIDGE_DOOR_TOP", mod.id, "KITCHEN_TALL",
                                    "APPLIANCE_FRIDGE", "THIET_BI_TU_LANH",
                                    fr_x0 + 2.0, 20.0 + fr_d - 26.0, split_z + 6.0, fr_w - 4.0, 26.0, fr_h - split_z - 10.0,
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
                        # Tủ trên tủ lạnh kẹp khít giữa 2 hồi bao (0 giao cắt!)
                        over_z0 = fridge_h + 30.0
                        if top_z_limit - over_z0 >= 250.0:
                            # Đáy, nóc & hậu tủ trên tủ lạnh lọt lòng [inner_x0, inner_x1]
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_OVER_BOTTOM", mod.id, "KITCHEN_TALL",
                                    "BOTTOM_PANEL", "MDF_THUNG",
                                    inner_x0, 0.0, over_z0, inner_w, encl_carcass_d, board_t,
                                )
                            )
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_OVER_TOP", mod.id, "KITCHEN_TALL",
                                    "TOP_PANEL", "MDF_THUNG",
                                    inner_x0, 0.0, top_z_limit - board_t, inner_w, encl_carcass_d, board_t,
                                )
                            )
                            seg_parts.append(
                                _make_box(
                                    f"{seg_prefix}{mod.id}_OVER_BACK", mod.id, "KITCHEN_TALL",
                                    "BACK_PANEL", "MDF_HAU",
                                    inner_x0, back_recess, over_z0 + board_t,
                                    inner_w, back_t, (top_z_limit - board_t) - (over_z0 + board_t),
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
                                z0=over_z0 + board_t,
                                z1=top_z_limit - board_t,
                                module_x0=tall_x0,
                                module_x1=tall_x0 + tall_w,
                                carcass_d=encl_carcass_d,
                                run_z0=over_z0,
                                run_z1=top_z_limit,
                                material_group="MDF_THUNG",
                                door_material=mod.door_material or "MDF_CANH",
                                module=ModuleSpec(
                                    id=f"{mod.id}_OVER",
                                    segment_id=seg.id,
                                    tier="UPPER",
                                    role="FRIDGE_OVER",
                                    width=tall_w,
                                    door_count=2 if tall_w >= 550.0 else 1,
                                ),
                            )
                            seg_upper_cells.append(over_cell)
                            seg_parts.extend(
                                populator.add_doors(
                                    over_cell,
                                    count=2 if tall_w >= 550.0 else 1,
                                    group="KITCHEN_TALL",
                                    beveled_45=False,
                                    audit_items=audit_items,
                                    bottom_overhang=0.0,
                                    add_handles=(populator.kitchen_handle_mode == "HANDLES"),
                                )
                            )
                    else:
                        # TALL_PANTRY hoặc OVEN_TOWER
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
                )
                seg_parts.extend(up)
                seg_upper_cells.extend(uc)

                # Thanh đèn LED gầm tủ trên (layer ABF_LED7, is_board=False)
                if spec.overrides.include_3d_appliances:
                    upper_span_w = sum(float(m.width) for m in seg_upper)
                    if upper_span_w > 120.0:
                        led_y = max(40.0, float(seg.upper_depth) - board_t - door_gap - 55.0)
                        seg_parts.append(
                            _make_box(
                                part_id=f"{seg_prefix}LED_UNDER_UPPER",
                                module_id=None,
                                group="KITCHEN_UPPER",
                                role="LED_STRIP_UNDER",
                                material_group="LED_GAM_TU",
                                x=upper_start_x + 25.0,
                                y=led_y,
                                z=upper_z0 - 7.0,
                                w=upper_span_w - 50.0,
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

                    if ceil_mods and (upper_end_x - ceiling_start_x) >= 200.0:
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
            )
            parts.extend(upper_parts)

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
