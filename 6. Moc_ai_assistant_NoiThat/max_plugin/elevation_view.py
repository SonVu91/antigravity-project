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


def compute_elevation_rects(
    compiled: Dict[str, Any],
    segment_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Chuyển danh sách parts của CompiledCabinet thành các hình chữ nhật mặt đứng 2D (X-Z)."""
    if not isinstance(compiled, dict):
        return []

    parts = compiled.get("parts")
    if not isinstance(parts, list):
        return []

    module_map, segment_module_ids = _extract_module_summaries(compiled, segment_id=segment_id)
    rects: List[Dict[str, Any]] = []

    for part in parts:
        if not isinstance(part, dict):
            continue
        origin = part.get("origin")
        size = part.get("size")
        if not isinstance(origin, dict) or not isinstance(size, dict):
            continue

        try:
            x = float(origin["x"])
            z = float(origin["z"])
            w = float(size["w"])
            h = float(size["h"])
        except (KeyError, TypeError, ValueError):
            continue

        if w <= 0.0 or h <= 0.0:
            continue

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

        mod_info = module_map.get(module_id) if isinstance(module_id, str) else None
        w_inner = mod_info.get("w_inner") if isinstance(mod_info, dict) else None
        anti_warp_required = (
            bool(mod_info.get("anti_warp_required", False))
            if isinstance(mod_info, dict)
            else False
        )

        title = module_id if isinstance(module_id, str) and module_id else part_id
        label_lines = [f"{title} ({role})" if role else title, f"{w:.0f} x {h:.0f} mm"]
        if w_inner is not None:
            try:
                label_lines.append(f"W_in: {float(w_inner):.0f} mm")
            except (TypeError, ValueError):
                pass
        if anti_warp_required:
            label_lines.append("[Chong cong]")

        rects.append(
            {
                "id": part_id,
                "module_id": module_id,
                "role": role,
                "group": group,
                "material_group": material_group,
                "x": x,
                "z": z,
                "w": w,
                "h": h,
                "w_inner": w_inner,
                "anti_warp_required": anti_warp_required,
                "label": "\n".join(label_lines),
            }
        )

    return rects


def _pick_rect_color_rgb(role: str, material_group: str, group: str) -> Tuple[int, int, int]:
    """Chọn màu tô phân biệt trực quan theo role / material_group / group."""
    role_u = role.upper()
    mat_u = material_group.upper()
    grp_u = group.upper()

    if "DRAWER" in role_u or "NGAN_KEO" in grp_u or "NGAN_KEO" in mat_u:
        return (215, 189, 226)  # Tím nhạt — Ngăn kéo
    if "KINH" in mat_u or "GLASS" in mat_u or "CANH_KINH" in grp_u:
        return (174, 214, 241)  # Xanh kính — Cánh kính
    if "CANH" in mat_u or "FILLER" in role_u or "TOP_FILLER" in role_u:
        return (245, 203, 167)  # Cam gỗ nhạt — Cánh / nẹp
    if "PLINTH" in role_u:
        return (213, 216, 220)  # Xám — Chân tủ
    return (234, 222, 201)  # Be gỗ — Thùng MDF_THUNG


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
        ) -> None:
            """Xóa scene cũ và vẽ lại toàn bộ mặt đứng 2D từ CompiledCabinet."""
            self._scene.clear()
            rects = compute_elevation_rects(compiled, segment_id=segment_id)
            if not rects:
                empty_item = self._scene.addText("Chưa có dữ liệu mặt đứng 2D.")
                empty_item.setDefaultTextColor(QtGui.QColor(120, 120, 120))
                return

            pen = QtGui.QPen(QtGui.QColor(60, 60, 60))
            pen.setWidthF(4.0)
            font = QtGui.QFont("Segoe UI", 28)

            for item in rects:
                x = float(item["x"])
                z = float(item["z"])
                w = float(item["w"])
                h = float(item["h"])
                scene_y = -(z + h)

                r, g, b = _pick_rect_color_rgb(
                    str(item.get("role", "")),
                    str(item.get("material_group", "")),
                    str(item.get("group", "")),
                )
                brush = QtGui.QBrush(QtGui.QColor(r, g, b, 210))
                rect_item = self._scene.addRect(x, scene_y, w, h, pen, brush)
                rect_item.setToolTip(str(item.get("label", "")))

                if w >= 120.0 and h >= 120.0:
                    text_item = self._scene.addText(str(item.get("label", "")), font)
                    text_item.setDefaultTextColor(QtGui.QColor(30, 30, 30))
                    bounds = text_item.boundingRect()
                    tx = x + max(4.0, (w - bounds.width()) / 2.0)
                    ty = scene_y + max(4.0, (h - bounds.height()) / 2.0)
                    text_item.setPos(tx, ty)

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
