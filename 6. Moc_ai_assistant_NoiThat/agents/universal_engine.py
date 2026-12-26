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
}
_NON_BOARD_ROLES: Set[str] = {
    "HANGING_ROD",
    "DOOR_HANDLE",
    "COUNTERTOP",
    "BACKSPLASH",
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


# ---------------------------------------------------------------------------
# LỚP 4: Zero-Overlap AABB Gate
# ---------------------------------------------------------------------------

def check_aabb_overlaps(parts: Sequence[PartIR], eps: float = 0.1) -> List[str]:
    """Cổng chống va chạm 3D: quét mọi cặp tấm ván `BOX`, trả về danh sách mọi giao cắt > eps (mm)."""
    boxes: List[Tuple[PartIR, float, float, float, float, float, float]] = []
    for p in parts:
        if p.geom_type != "BOX":
            continue
        role_u = str(p.role or "").strip().upper()
        mat_u = str(p.material_group or "").strip().upper()
        if role_u in _NON_BOARD_ROLES or mat_u in _NON_BOARD_MATERIAL_GROUPS:
            continue
        x0 = float(p.origin.x)
        y0 = float(p.origin.y)
        z0 = float(p.origin.z)
        x1 = x0 + float(p.size.w)
        y1 = y0 + float(p.size.d)
        z1 = z0 + float(p.size.h)
        boxes.append((p, x0, x1, y0, y1, z0, z1))

    overlaps: List[str] = []
    n = len(boxes)
    for i in range(n):
        pi, ax0, ax1, ay0, ay1, az0, az1 = boxes[i]
        for j in range(i + 1, n):
            pj, bx0, bx1, by0, by1, bz0, bz1 = boxes[j]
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
            parts.append(
                _make_box(
                    part_id=f"{pl.module.id}_BACK",
                    module_id=pl.module.id,
                    group=group,
                    role="BACK_PANEL",
                    material_group="MDF_HAU",
                    x=cell_x0,
                    y=self.back_recess,
                    z=z_inner_0,
                    w=cell_x1 - cell_x0,
                    d=self.back_t,
                    h=z_inner_1 - z_inner_0,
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
        brace_d = carcass_d - 2.0 * t
        if brace_d > 10.0 and w >= 2.0 * t:
            num_spans = max(1, int(math.ceil((w - t) / 600.0)))
            step = (w - t) / num_spans
            for i in range(num_spans + 1):
                bx = x0 + i * step
                parts.append(
                    _make_box(
                        part_id=f"{run_id}_TOP_FILLER_BRACE_{i + 1}",
                        module_id=None,
                        group=group,
                        role="TOP_FILLER",
                        material_group="MDF_THUNG",
                        x=bx,
                        y=t,
                        z=z0,
                        w=t,
                        d=brace_d,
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
        door_stop: float = 50.0,
        anti_warp_h: float = 2000.0,
    ) -> None:
        self.board_t = float(board_t)
        self.back_t = float(back_t)
        self.door_gap = float(door_gap)
        self.finger_gap = float(finger_gap)
        self.door_stop = float(door_stop)
        self.anti_warp_h = float(anti_warp_h)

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
                run_h = cell.run_z1 - cell.run_z0
                front_slot = (run_h - (count + 1) * gap) / count
                fz0 = cell.run_z0 + gap + idx * (front_slot + gap)
                fx0 = cell.module_x0 + 0.5 * gap
                fw = cell.module_w - gap
                fy0 = cell.carcass_d + gap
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
                # Tay nắm phụ kiện tag 9. Phu kien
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
    ) -> List[PartIR]:
        if count <= 0:
            return []
        t = self.board_t
        gap = self.door_gap
        door_role = "DOOR_BEVELED_45" if beveled_45 else "DOOR_WOOD"
        total_w = cell.module_w - (count + 1) * gap
        if total_w <= 20.0:
            return []
        single_w = total_w / count
        door_h = (cell.run_z1 - cell.run_z0) - 2.0 * gap
        dz0 = cell.run_z0 + gap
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
            if not beveled_45:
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
            if rules.get("door_mode") == "DRAWER_FRONT" or role in {"COOKTOP", "POT_DRAWER"}:
                drw_n = (
                    mod.drawer_count
                    if (mod is not None and mod.drawer_count)
                    else int(rules.get("drawer_count", 2 if role in {"COOKTOP", "POT_DRAWER"} else 1))
                )
                drw_parts, _ = self.add_drawer_bank(cell, count=drw_n, group=group, outer_fronts=True)
                parts.extend(drw_parts)
                return parts

            if role in {"KNIFE_BOARD", "PULLOUT_SPICE", "TRASH_BIN"}:
                drw_parts, _ = self.add_drawer_bank(cell, count=1, group=group, outer_fronts=True)
                parts.extend(drw_parts)
                return parts

            if role in {"SINK", "RICE_BIN", "DISH_RACK", "HOOD"} or rules.get("no_middle_shelf"):
                beveled = cell.tier == "UPPER"
                parts.extend(self.add_doors(cell, count=default_doors, group=group, beveled_45=beveled))
                return parts

            # Khoang tủ bếp thường (BASE_STORAGE / PREP / UPPER_STORAGE)
            shelf_n = 1 if cell.tier == "BASE" else 2
            parts.extend(self.add_shelves(cell, count=shelf_n, group=group))
            parts.extend(
                self.add_doors(cell, count=default_doors, group=group, beveled_45=(cell.tier == "UPPER"))
            )
            return parts

        # ---- Nhánh Tủ Áo ----
        if cabinet_type == "wardrobe":
            if cell.tier == "UPPER":
                # Khoang kịch trần: không đợt giữa (để vali/chăn màn), cánh vát 45°
                parts.extend(
                    self.add_doors(cell, count=default_doors, group=group, beveled_45=True, audit_items=audit_items)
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
) -> List[List[_ModulePlacement]]:
    """Gom dãy khoang theo trục X thành các dải thùng liên tục (tách riêng khi separate_carcass hoặc floor_cavity)."""
    runs: List[List[_ModulePlacement]] = []
    current_run: List[_ModulePlacement] = []
    cursor_x = 0.0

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
            mod.module_overrides.get("material_group")
            or rules.get("material_group")
            or ("WPB_THUNG" if role_u == "SINK" else "MDF_THUNG")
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
) -> Tuple[List[PartIR], List[MepPoint]]:
    """Tạo mặt đá COUNTERTOP (EXTRUDED_POLY đục lỗ chậu/bếp từ), kính ốp BACKSPLASH và điểm MEP."""
    parts: List[PartIR] = []
    mep_points: List[MepPoint] = []
    stone_d = base_depth + stone_overhang
    stone_z0 = counter_h - stone_t

    outer_2d: List[Tuple[float, float]] = [
        (0.0, 0.0),
        (round(total_w, 4), 0.0),
        (round(total_w, 4), round(stone_d, 4)),
        (0.0, round(stone_d, 4)),
    ]
    holes_2d: List[List[Tuple[float, float]]] = []

    for cell in base_cells:
        cx = cell.center_x
        if cell.role == "SINK":
            cw = 720.0
            cd = 420.0
            if cell.module and cell.module.cutout:
                cw, cd = float(cell.module.cutout.w), float(cell.module.cutout.d)
            elif cell.catalog_item and cell.catalog_item.cutout_mm:
                cw, cd = float(cell.catalog_item.cutout_mm.w), float(cell.catalog_item.cutout_mm.d)
            cw = min(cw, cell.inner_w - 20.0)
            hx0 = cx - 0.5 * cw
            hy0 = max(65.0, (stone_d - cd) * 0.5)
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
                    code="CAP_THOAT_NUOC_CHAU",
                    x=round(cx, 2),
                    y=0.0,
                    elevation_z=500.0,
                    ref_z="FLOOR",
                    label=f"Cấp/thoát nước chậu rửa ({cell.module_id})",
                )
            )
        elif cell.role == "COOKTOP":
            cw = 700.0
            cd = 400.0
            if cell.module and cell.module.cutout:
                cw, cd = float(cell.module.cutout.w), float(cell.module.cutout.d)
            elif cell.catalog_item and cell.catalog_item.cutout_mm:
                cw, cd = float(cell.catalog_item.cutout_mm.w), float(cell.catalog_item.cutout_mm.d)
            cw = min(cw, cell.inner_w - 20.0)
            hx0 = cx - 0.5 * cw
            hy0 = max(65.0, (stone_d - cd) * 0.5)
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

    parts.append(
        PartIR(
            id="KITCHEN_COUNTERTOP",
            module_id=None,
            group="COUNTERTOP",
            role="COUNTERTOP",
            material_group="DA_MAT_BEP",
            geom_type="EXTRUDED_POLY",
            origin=Point3D(x=0.0, y=0.0, z=round(stone_z0, 4)),
            size=Size3D(w=round(total_w, 4), d=round(stone_d, 4), h=round(stone_t, 4)),
            extrude_plane="XY",
            outer_2d=outer_2d,
            holes_2d=holes_2d,
            thickness=round(stone_t, 4),
            skp_export=True,
            max_only=False,
        )
    )

    parts.append(
        _make_box(
            part_id="KITCHEN_BACKSPLASH",
            module_id=None,
            group="BACKSPLASH",
            role="BACKSPLASH",
            material_group="KINH_OP_BEP",
            x=0.0,
            y=0.0,
            z=counter_h,
            w=total_w,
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
) -> Tuple[List[PartIR], List[Cell]]:
    t = shell_builder.board_t
    door_gap = populator.door_gap
    carcass_d = depth - t - door_gap
    runs = _group_into_runs(modules, base_dir=base_dir)
    all_parts: List[PartIR] = []
    all_cells: List[Cell] = []

    for run_idx, run in enumerate(runs, start=1):
        run_id = f"{tier_name}_RUN_{run_idx}"
        if len(run) == 1 and run[0].floor_cavity:
            pl = run[0]
            cavity_cell = Cell(
                module_id=pl.module.id,
                role=str(pl.module.role or "").strip().upper(),
                tier=tier_name,
                x0=pl.x0,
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
        door_stop=50.0,
        anti_warp_h=float(params.get("anti_warp_door_height_threshold", 2000.0)),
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
        has_dishwasher = any(str(m.role).upper() == "DISHWASHER" for m in base_mods)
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

        base_z0 = plinth_h
        base_z1 = counter_h - stone_t
        base_parts, base_cells = _compile_tier(
            tier_name="BASE",
            group_name="KITCHEN_BASE",
            modules=base_mods,
            depth=float(seg0.base_depth),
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
        )
        parts.extend(base_parts)

        # Mặt đá + Kính ốp bếp + MEP
        stone_parts, stone_mep = _build_countertop_and_backsplash(
            total_w=total_w,
            base_depth=float(seg0.base_depth),
            counter_h=counter_h,
            stone_t=stone_t,
            stone_overhang=stone_overhang,
            backsplash_h=backsplash_h,
            base_cells=base_cells,
        )
        parts.extend(stone_parts)
        mep_points.extend(stone_mep)

        upper_cells: List[Cell] = []
        if upper_mods:
            upper_z0 = counter_h + backsplash_h
            upper_z1 = ceiling_h - top_filler_h
            upper_parts, upper_cells = _compile_tier(
                tier_name="UPPER",
                group_name="KITCHEN_UPPER",
                modules=upper_mods,
                depth=float(seg0.upper_depth),
                z0=upper_z0,
                z1=upper_z1,
                cabinet_type="kitchen",
                use_top_rails=False,
                plinth_h=0.0,
                plinth_recess=0.0,
                top_filler_h=top_filler_h,
                counter_height=counter_h,
                shell_builder=shell_builder,
                populator=populator,
                audit_items=audit_items,
                base_dir=base_dir,
            )
            parts.extend(upper_parts)
            for uc in upper_cells:
                if uc.role == "HOOD":
                    mep_points.append(
                        MepPoint(
                            type="DIEN",
                            code="O_CAM_HUT_MUI",
                            x=round(uc.center_x, 2),
                            y=0.0,
                            elevation_z=round(upper_z0 + 250.0, 2),
                            ref_z="FLOOR",
                            label=f"Ổ cắm máy hút mùi ({uc.module_id})",
                        )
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
    else:
        raise ValueError(f"Giai đoạn 1 hỗ trợ cabinet_type='kitchen' và 'wardrobe' (nhận: {spec.cabinet_type!r}).")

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
