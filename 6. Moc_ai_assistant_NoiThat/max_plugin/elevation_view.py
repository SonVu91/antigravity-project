"""Khung xem trước mặt đứng 2D (QGraphicsView / QPainter) cho Plugin 3ds Max 2023.

TUYỆT ĐỐI KHÔNG import pymxs hay thư viện ngoài (chỉ Python 3.9 stdlib + PySide2 có guard).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from PySide2 import QtCore, QtGui, QtWidgets  # type: ignore
except ImportError:
    QtCore = None  # type: ignore
    QtGui = None  # type: ignore
    QtWidgets = None  # type: ignore


def _extract_module_summaries(
    compiled: Dict[str, Any],
    segment_id: Optional[str] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Optional[Set[str]]]:
    """Trích bản đồ module_id -> thông số summary_2d.elevations (w_inner, anti_warp_required)."""
    summary_2d = compiled.get("summary_2d")
    if not isinstance(summary_2d, dict):
        return {}, None

    elevations = summary_2d.get("elevations")
    if not isinstance(elevations, list):
        return {}, None

    module_map: Dict[str, Dict[str, Any]] = {}
    segment_module_ids: Optional[Set[str]] = set() if segment_id is not None else None

    for elev in elevations:
        if not isinstance(elev, dict):
            continue
        elev_seg_id = elev.get("segment_id")
        if segment_id is not None and elev_seg_id != segment_id:
            continue
        modules = elev.get("modules")
        if not isinstance(modules, list):
            continue
        for mod in modules:
            if not isinstance(mod, dict):
                continue
            mod_id = mod.get("id")
            if isinstance(mod_id, str) and mod_id:
                module_map[mod_id] = mod
                if segment_module_ids is not None:
                    segment_module_ids.add(mod_id)

    return module_map, segment_module_ids


_FRONT_ROLES: Set[str] = {
    "DOOR",
    "DOOR_WOOD",
    "DOOR_GLASS",
    "DOOR_GLASS_FRAME",
    "DOOR_GLASS_PANEL",
    "DOOR_GLASS_PANE",
    "DOOR_BEVELED_45",
    "SLIDING_DOOR",
    "DOOR_HANDLE",
    "OUTER_DRAWER",
    "OUTER_DRAWER_BOX",
    "OPEN_SHELF_LOWER_COVER",
    "ROUNDED_LOWER_COVER",
    "ROUNDED_TOP_COVER",
    "ROUNDED_FRONT_POST",
    "UPPER_FINGER_BACKING",
    "PLINTH",
    "TOP_FILLER",
    "WALL_FILLER_LEFT",
    "WALL_FILLER_RIGHT",
    "AUTO_FILLER",
    "CLAD_PANEL_LEFT",
    "CLAD_PANEL_RIGHT",
}

_FRONT_EXCLUDED_ROLES: Set[str] = {
    "SHELF",
    "HANGING_ROD",
    "SIDE_LEFT",
    "SIDE_RIGHT",
    "BOTTOM_PANEL",
    "TOP_PANEL",
    "BACK_PANEL",
    "INNER_DRAWER_BOX",
    "DRAWER_HINGE_SPACER",
    "INNER_DRAWERS",
}

_DOOR_AND_HANDLE_ROLES: Set[str] = {
    "DOOR",
    "DOOR_WOOD",
    "DOOR_GLASS",
    "DOOR_GLASS_FRAME",
    "DOOR_GLASS_PANEL",
    "DOOR_GLASS_PANE",
    "DOOR_BEVELED_45",
    "SLIDING_DOOR",
    "DOOR_HANDLE",
}

_STRUCTURAL_TRIM_ROLES: Set[str] = {
    "PLINTH",
    "TOP_FILLER",
    "WALL_FILLER_LEFT",
    "WALL_FILLER_RIGHT",
    "AUTO_FILLER",
    "CLAD_PANEL_LEFT",
    "CLAD_PANEL_RIGHT",
}


def _is_front_part(part_id: str, role: str, group: str) -> bool:
    role_u = role.upper()
    if role_u in _FRONT_EXCLUDED_ROLES:
        return False
    grp_u = group.upper()
    pid_u = part_id.upper()
    if "CANH" in grp_u or role_u in _FRONT_ROLES:
        return True
    return any(tok in pid_u for tok in ("_DOOR", "_HANDLE", "_OUTER_DRW", "_FILLER", "_PLINTH"))


def _front_z_order(role: str, part_id: str) -> int:
    role_u = role.upper()
    pid_u = part_id.upper()
    if role_u == "DOOR_HANDLE" or "_HANDLE" in pid_u:
        return 30
    if role_u == "DOOR_GLASS_FRAME":
        return 20
    if role_u in ("DOOR_GLASS_PANE", "DOOR_GLASS_PANEL", "DOOR_GLASS"):
        return 19
    if role_u in (
        "OPEN_SHELF_LOWER_COVER",
        "ROUNDED_LOWER_COVER",
        "ROUNDED_TOP_COVER",
        "ROUNDED_FRONT_POST",
    ):
        return 18
    if role_u == "UPPER_FINGER_BACKING":
        return 12
    if role_u in _STRUCTURAL_TRIM_ROLES or any(tok in pid_u for tok in ("_FILLER", "_PLINTH")):
        return 10
    return 15


def _is_section_part(part_id: str, role: str, group: str, max_only: bool) -> bool:
    role_u = role.upper()
    pid_u = part_id.upper()
    if role_u in _DOOR_AND_HANDLE_ROLES:
        return False
    if any(tok in pid_u for tok in ("_DOOR", "_HANDLE", "_SLIDE_")):
        return False
    if max_only:
        return True
    return role_u in _STRUCTURAL_TRIM_ROLES


def _section_z_order(role: str) -> int:
    role_u = role.upper()
    if role_u == "BACK_PANEL":
        return 5
    if role_u in _STRUCTURAL_TRIM_ROLES:
        return 10
    if role_u in {"SIDE_LEFT", "SIDE_RIGHT", "BOTTOM_PANEL", "TOP_PANEL", "SHELF"}:
        return 15
    if role_u in {"INNER_DRAWER_BOX", "OUTER_DRAWER_BOX", "DRAWER_HINGE_SPACER"}:
        return 20
    if role_u == "HANGING_ROD":
        return 25
    return 15


_PLAN_EXCLUDED_ROLES: Set[str] = {
    "UPPER_CABINET",
    "TOP_PANEL",
    "BOTTOM_PANEL",
    "SHELF",
    "PLINTH",
    "TOP_FILLER",
    "UPPER_FINGER_BACKING",
}

_PLAN_ALLOWED_ROLES: Set[str] = {
    "BACK_PANEL",
    "WALL_FILLER_LEFT",
    "WALL_FILLER_RIGHT",
    "CLAD_PANEL_LEFT",
    "CLAD_PANEL_RIGHT",
    "AUTO_FILLER",
    "SIDE_LEFT",
    "SIDE_RIGHT",
    "DRAWER_HINGE_SPACER",
    "INNER_DRAWER_BOX",
    "OUTER_DRAWER_BOX",
    "DRAWER_SIDE_L",
    "DRAWER_SIDE_R",
    "DRAWER_BACK",
    "HANGING_ROD",
    "DOOR_WOOD",
    "DOOR_BEVELED_45",
    "DOOR_GLASS_FRAME",
    "DOOR_GLASS_PANE",
    "DOOR_GLASS_PANEL",
    "DOOR_GLASS",
    "SLIDING_DOOR",
    "DOOR_HANDLE",
}


def _is_plan_part(part_id: str, role: str, group: str, max_only: bool) -> bool:
    pid_u = part_id.upper()
    role_u = role.upper()
    if "_UPP_" in pid_u or "_UPPER" in pid_u or role_u in _PLAN_EXCLUDED_ROLES:
        return False
    if role_u in _PLAN_ALLOWED_ROLES:
        return True
    return False


def _plan_z_order(role: str) -> int:
    role_u = role.upper()
    if role_u == "BACK_PANEL":
        return 5
    if role_u in {
        "WALL_FILLER_LEFT",
        "WALL_FILLER_RIGHT",
        "CLAD_PANEL_LEFT",
        "CLAD_PANEL_RIGHT",
        "AUTO_FILLER",
    }:
        return 10
    if role_u in {"SIDE_LEFT", "SIDE_RIGHT", "DRAWER_HINGE_SPACER"}:
        return 15
    if role_u in {
        "INNER_DRAWER_BOX",
        "OUTER_DRAWER_BOX",
        "DRAWER_SIDE_L",
        "DRAWER_SIDE_R",
        "DRAWER_BACK",
    }:
        return 20
    if role_u == "HANGING_ROD":
        return 25
    if role_u in {
        "DOOR_WOOD",
        "DOOR_BEVELED_45",
        "DOOR_GLASS_FRAME",
        "DOOR_GLASS_PANE",
        "DOOR_GLASS_PANEL",
        "DOOR_GLASS",
        "SLIDING_DOOR",
    }:
        return 30
    if role_u == "DOOR_HANDLE":
        return 35
    return 15


def compute_elevation_rects(
    compiled: Dict[str, Any],
    segment_id: Optional[str] = None,
    view_mode: str = "ALL",
) -> List[Dict[str, Any]]:
    """Chuyển danh sách parts của CompiledCabinet thành các hình chữ nhật 2D.

    view_mode:
    - "ALL" (mặc định): giữ toàn bộ parts mặt đứng (X-Z) như cũ (tương thích ngược 100%).
    - "FRONT": chỉ hiển thị mặt đứng cánh, tay nắm, ngăn kéo ngoài, chân/phào/nẹp.
    - "SECTION": ẩn cánh/tay nắm, chỉ hiển thị mặt cắt kết cấu & bố trí nội thất bên trong.
    - "PLAN": chiếu mặt bằng cắt ngang (X-Y) từ trên xuống cho tầng dưới.
    """
    if not isinstance(compiled, dict):
        return []

    parts = compiled.get("parts")
    if not isinstance(parts, list):
        return []

    mode = str(view_mode or "ALL").strip().upper()
    has_detail = any(isinstance(p, dict) and bool(p.get("max_only")) for p in parts)

    module_map, segment_module_ids = _extract_module_summaries(compiled, segment_id=segment_id)
    rects: List[Dict[str, Any]] = []

    open_module_ids: Set[str] = set()
    glass_module_ids: Set[str] = set()
    if has_detail and mode == "FRONT":
        all_module_ids: Set[str] = set()
        low_door_module_ids: Set[str] = set()
        for p in parts:
            if not isinstance(p, dict):
                continue
            mid = p.get("module_id")
            if not isinstance(mid, str) or not mid:
                continue
            all_module_ids.add(mid)
            p_role = str(p.get("role", "")).upper()
            p_id_u = str(p.get("id", "")).upper()
            is_upper_part = "_UPP_" in p_id_u or "_UPPER" in p_id_u
            if not is_upper_part:
                if p_role in (
                    "DOOR_WOOD",
                    "DOOR_GLASS_PANE",
                    "DOOR_GLASS_PANEL",
                    "DOOR_GLASS",
                    "SLIDING_DOOR",
                ):
                    low_door_module_ids.add(mid)
                if p_role in ("DOOR_GLASS_PANE", "DOOR_GLASS_PANEL", "DOOR_GLASS"):
                    glass_module_ids.add(mid)
        open_module_ids = all_module_ids - low_door_module_ids

    for part in parts:
        if not isinstance(part, dict):
            continue
        origin = part.get("origin")
        size = part.get("size")
        if not isinstance(origin, dict) or not isinstance(size, dict):
            continue

        if mode == "PLAN":
            try:
                x = float(origin["x"])
                y_val = float(origin["y"])
                w = float(size["w"])
                d_val = float(size["d"])
            except (KeyError, TypeError, ValueError):
                continue

            if w <= 0.0 or d_val <= 0.0:
                continue
            z = y_val
            h = d_val
        else:
            try:
                x = float(origin["x"])
                z = float(origin["z"])
                w = float(size["w"])
                h = float(size["h"])
            except (KeyError, TypeError, ValueError):
                continue

            if w <= 0.0 or h <= 0.0:
                continue
            y_val = None
            d_val = None

        part_seg_id = part.get("segment_id")
        if segment_id is not None and part_seg_id is not None and part_seg_id != segment_id:
            continue

        module_id = part.get("module_id")
        if (
            segment_id is not None
            and segment_module_ids
            and isinstance(module_id, str)
            and module_id not in segment_module_ids
        ):
            continue

        part_id = str(part.get("id", ""))
        role = str(part.get("role", ""))
        group = str(part.get("group", ""))
        material_group = str(part.get("material_group", "MDF_THUNG"))
        max_only = bool(part.get("max_only", False))

        z_order = 0
        display_role = role
        role_u = role.upper()
        pid_u = part_id.upper()
        if has_detail and mode == "FRONT":
            if role_u == "UPPER_FINGER_BACKING":
                z_order = 12
            elif isinstance(module_id, str) and module_id in open_module_ids:
                if role_u == "BACK_PANEL":
                    z_order = 6
                elif role_u in ("SIDE_LEFT", "SIDE_RIGHT", "BOTTOM_PANEL", "TOP_PANEL", "SHELF"):
                    z_order = 14
                elif role_u in (
                    "OPEN_SHELF_LOWER_COVER",
                    "ROUNDED_LOWER_COVER",
                    "ROUNDED_TOP_COVER",
                    "ROUNDED_FRONT_POST",
                ):
                    z_order = 18
                elif _is_front_part(part_id, role, group):
                    z_order = _front_z_order(role, part_id)
                else:
                    continue
            elif (
                isinstance(module_id, str)
                and module_id in glass_module_ids
                and role_u in ("SHELF", "INNER_DRAWER_BOX", "HANGING_ROD")
                and "_UPP_" not in pid_u
                and "_UPPER" not in pid_u
            ):
                z_order = 12
                if role_u == "SHELF":
                    display_role = "GLASS_INTERIOR_SHELF"
                elif role_u == "HANGING_ROD":
                    display_role = "GLASS_INTERIOR_ROD"
            else:
                if not _is_front_part(part_id, role, group):
                    continue
                z_order = _front_z_order(role, part_id)
        elif has_detail and mode == "SECTION":
            if not _is_section_part(part_id, role, group, max_only):
                continue
            z_order = _section_z_order(role)
        elif has_detail and mode == "PLAN":
            if not _is_plan_part(part_id, role, group, max_only):
                continue
            z_order = _plan_z_order(role)

        mod_info = module_map.get(module_id) if isinstance(module_id, str) else None
        w_inner = mod_info.get("w_inner") if isinstance(mod_info, dict) else None
        anti_warp_required = (
            bool(mod_info.get("anti_warp_required", False))
            if isinstance(mod_info, dict)
            else False
        )

        title = module_id if isinstance(module_id, str) and module_id else part_id
        dim_text = f"{w:.0f} x {d_val:.0f} mm" if mode == "PLAN" and d_val is not None else f"{w:.0f} x {h:.0f} mm"
        label_lines = [f"{title} ({display_role})" if display_role else title, dim_text]
        if w_inner is not None:
            try:
                label_lines.append(f"W_in: {float(w_inner):.0f} mm")
            except (TypeError, ValueError):
                pass
        if anti_warp_required:
            label_lines.append("[Chong cong]")

        rect_dict: Dict[str, Any] = {
            "id": part_id,
            "module_id": module_id,
            "role": display_role,
            "group": group,
            "material_group": material_group,
            "x": x,
            "z": z,
            "w": w,
            "h": h,
            "w_inner": w_inner,
            "anti_warp_required": anti_warp_required,
            "z_order": z_order,
            "label": "\n".join(label_lines),
        }
        if mode == "PLAN" and y_val is not None and d_val is not None:
            rect_dict["y"] = y_val
            rect_dict["d"] = d_val
        rects.append(rect_dict)

    if has_detail and mode in ("FRONT", "SECTION", "PLAN"):
        rects.sort(key=lambda item: int(item.get("z_order", 0)))

    return rects


def _pick_rect_color_rgba(role: str, material_group: str, group: str) -> Tuple[int, int, int, int]:
    """Chọn màu tô (R, G, B, Alpha) phân biệt trực quan theo role / material_group / group."""
    role_u = role.upper()
    mat_u = material_group.upper()
    grp_u = group.upper()

    if role_u == "DOOR_HANDLE":
        return (70, 76, 84, 240)  # Xám đậm nổi bật — Tay nắm
    if role_u == "DOOR_BEVELED_45":
        return (236, 190, 146, 220)  # Cam ấm — Cánh vát chéo 45°
    if role_u == "DRAWER_HINGE_SPACER":
        return (250, 215, 160, 225)  # Vàng cam nhạt — Nẹp chặn bản lề 60mm
    if role_u in ("HANGING_ROD", "GLASS_INTERIOR_ROD"):
        return (158, 168, 178, 240)  # Xám inox — Suốt treo
    if role_u == "UPPER_FINGER_BACKING":
        return (180, 150, 120, 225)  # Nâu gỗ đậm — Khe móc ngang 25mm
    if role_u in ("OPEN_SHELF_LOWER_COVER", "ROUNDED_LOWER_COVER", "ROUNDED_TOP_COVER"):
        return (245, 203, 167, 225)  # Cam gỗ nhạt — Tấm che kín đáy / đầu hồi
    if role_u == "ROUNDED_FRONT_POST":
        return (222, 205, 180, 225)  # Trụ bo cong mặt trước
    if role_u == "DOOR_GLASS_FRAME":
        return (62, 66, 72, 235)  # Khung nhôm cánh kính
    if (
        role_u in ("DOOR_GLASS", "DOOR_GLASS_PANE", "DOOR_GLASS_PANEL")
        or "KINH" in mat_u
        or "GLASS" in mat_u
        or "CANH_KINH" in grp_u
    ):
        return (174, 214, 241, 155)  # Xanh kính bán trong suốt — Cánh kính
    if "DRAWER" in role_u or "NGAN_KEO" in grp_u or "NGAN_KEO" in mat_u:
        return (215, 189, 226, 215)  # Tím nhạt — Ngăn kéo
    if role_u == "BACK_PANEL":
        return (242, 236, 224, 190)  # Be sáng — Hậu tủ
    if "CANH" in mat_u or "FILLER" in role_u or "TOP_FILLER" in role_u:
        return (245, 203, 167, 215)  # Cam gỗ nhạt — Cánh / nẹp
    if "PLINTH" in role_u:
        return (213, 216, 220, 220)  # Xám — Chân tủ
    return (234, 222, 201, 210)  # Be gỗ — Thùng MDF_THUNG


def _pick_rect_color_rgb(role: str, material_group: str, group: str) -> Tuple[int, int, int]:
    """Giữ tương thích ngược trả về bộ màu (R, G, B)."""
    r, g, b, _ = _pick_rect_color_rgba(role, material_group, group)
    return (r, g, b)


if QtWidgets is not None and QtGui is not None and QtCore is not None:

    class ElevationView(QtWidgets.QGraphicsView):
        """Widget QGraphicsView hiển thị mặt đứng 2D của CompiledCabinet."""

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self._scene = QtWidgets.QGraphicsScene(self)
            self.setScene(self._scene)
            self.setRenderHint(QtGui.QPainter.Antialiasing, True)
            self.setBackgroundBrush(QtGui.QBrush(QtGui.QColor(250, 250, 252)))
            self.setMinimumHeight(260)

        def render_compiled(
            self,
            compiled: Dict[str, Any],
            segment_id: Optional[str] = None,
            view_mode: str = "ALL",
        ) -> None:
            """Xóa scene cũ và vẽ lại toàn bộ mặt đứng / mặt cắt / mặt bằng 2D từ CompiledCabinet."""
            self._scene.clear()
            mode = str(view_mode or "ALL").strip().upper()
            rects = compute_elevation_rects(compiled, segment_id=segment_id, view_mode=mode)
            if not rects:
                empty_item = self._scene.addText("Chưa có dữ liệu 2D.")
                empty_item.setDefaultTextColor(QtGui.QColor(120, 120, 120))
                return

            pen = QtGui.QPen(QtGui.QColor(60, 60, 60))
            pen.setWidthF(4.0)
            font = QtGui.QFont("Segoe UI", 26)

            for item in rects:
                x = float(item["x"])
                z = float(item["z"])
                w = float(item["w"])
                h = float(item["h"])
                scene_y = z if mode == "PLAN" else -(z + h)

                r, g, b, alpha = _pick_rect_color_rgba(
                    str(item.get("role", "")),
                    str(item.get("material_group", "")),
                    str(item.get("group", "")),
                )
                brush = QtGui.QBrush(QtGui.QColor(r, g, b, alpha))
                rect_item = self._scene.addRect(x, scene_y, w, h, pen, brush)
                rect_item.setToolTip(str(item.get("label", "")))

                # Ẩn nhãn trên chi tiết hẹp (w < 80mm hoặc h < 40mm) để tránh chữ đè nhau
                if w >= 80.0 and h >= 40.0:
                    full_label = str(item.get("label", ""))
                    if w < 180.0 or h < 110.0:
                        display_label = f"{w:.0f}x{h:.0f}"
                    else:
                        display_label = full_label
                    text_item = self._scene.addText(display_label, font)
                    text_item.setDefaultTextColor(QtGui.QColor(30, 30, 30))
                    bounds = text_item.boundingRect()
                    if bounds.width() <= w * 0.95 and bounds.height() <= h * 0.95:
                        tx = x + max(4.0, (w - bounds.width()) / 2.0)
                        ty = scene_y + max(4.0, (h - bounds.height()) / 2.0)
                        text_item.setPos(tx, ty)
                    else:
                        self._scene.removeItem(text_item)

            if mode == "PLAN":
                content_rect = self._scene.itemsBoundingRect()
                guide_font = QtGui.QFont("Segoe UI", 28)
                guide_font.setBold(True)
                top_label = self._scene.addText("TƯỜNG (HẬU TỦ)", guide_font)
                top_label.setDefaultTextColor(QtGui.QColor(70, 90, 110))
                top_b = top_label.boundingRect()
                top_label.setPos(
                    content_rect.center().x() - top_b.width() / 2.0,
                    content_rect.top() - top_b.height() - 24.0,
                )
                bot_label = self._scene.addText("MẶT TRƯỚC (CÁNH TỦ)", guide_font)
                bot_label.setDefaultTextColor(QtGui.QColor(70, 90, 110))
                bot_b = bot_label.boundingRect()
                bot_label.setPos(
                    content_rect.center().x() - bot_b.width() / 2.0,
                    content_rect.bottom() + 24.0,
                )

            scene_rect = self._scene.itemsBoundingRect().adjusted(-120.0, -120.0, 120.0, 120.0)
            self._scene.setSceneRect(scene_rect)
            self.fitInView(scene_rect, QtCore.Qt.KeepAspectRatio)

        def resizeEvent(self, event: Any) -> None:
            super().resizeEvent(event)
            rect = self._scene.sceneRect()
            if not rect.isNull():
                self.fitInView(rect, QtCore.Qt.KeepAspectRatio)

else:
    ElevationView = None  # type: ignore
