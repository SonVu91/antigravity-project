"""UI Panel PySide2 Singleton gắn GetQMaxMainWindow() cho 3ds Max 2023.

Thuần Python 3.9 stdlib + nội bộ max_plugin.* + PySide2 / qtmax / pymxs có guard.
Main Thread chỉ chạy pymxs; mọi lời gọi HTTP chạy trên QThread (ApiWorker).
"""

from __future__ import annotations

import base64
import copy
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from max_plugin.api_client import ApiWorker
from max_plugin.appdata_codec import (
    check_sync_drift,
    ensure_unique_cabinet_root,
    load_node_appdata,
)
from max_plugin.elevation_view import ElevationView
from max_plugin.max_builder import build_compiled_cabinet, read_box_input
from max_plugin.smart_resize import (
    clear_slice_preview_planes,
    create_slice_preview_planes,
    measure_nodes_bbox,
    smart_resize_nodes,
)

try:
    from PySide2 import QtCore, QtWidgets  # type: ignore
except ImportError:
    QtCore = None  # type: ignore
    QtWidgets = None  # type: ignore

try:
    import qtmax  # type: ignore
except ImportError:
    qtmax = None  # type: ignore

try:
    import pymxs  # type: ignore
except ImportError:
    pymxs = None  # type: ignore


DEFAULT_SERVER_URL: str = "http://127.0.0.1:8000"
_PANEL_INSTANCE: Any = None
_ALLOWED_REF_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
_EXT_TO_MIME: Dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
_MAX_REF_IMAGE_BYTES: int = 10 * 1024 * 1024

PRESET_TEMPLATES: Tuple[Tuple[str, str], ...] = (
    ("STD_3BAY", "3 khoang tiêu chuẩn (Treo dài + Treo ngắn + Đợt)"),
    ("GLASS_3BAY", "3 khoang + 1 khoang cánh kính"),
    ("MASTER_4BAY", "4 khoang Master (2 treo + 1 đợt + 1 cánh kính)"),
    ("SLIDING_2BAY", "2 khoang cánh lùa hiện đại"),
    ("OUTER_DRW_3BAY", "3 khoang + Ngăn kéo ngoài"),
    ("SHOWROOM_4BAY", "Mẫu phòng ngủ: Hộc hở trái + 2 khoang gỗ/kính + Bo cong phải"),
)

DOOR_TYPE_LABELS: Tuple[Tuple[str, str], ...] = (
    ("HINGED", "Cánh mở"),
    ("SLIDING", "Cánh lùa"),
)

UPPER_DOOR_STYLE_LABELS: Tuple[Tuple[str, str], ...] = (
    ("BEVELED_45", "Vát 45° khe móc 25mm"),
    ("HANDLE", "Tay nắm nổi"),
)

MODULE_ROLE_LABELS: Tuple[Tuple[str, str], ...] = (
    ("HANGING_LONG", "Treo áo dài"),
    ("HANGING_SHORT", "Treo 2 tầng"),
    ("SHELVES", "Đợt gấp đồ"),
    ("OPEN_SHELF", "Hộc trang trí hở"),
    ("ROUNDED_END_SHELF", "Kệ bo cong đầu hồi"),
)

DOOR_MATERIAL_LABELS: Tuple[Tuple[str, str], ...] = (
    ("WOOD", "Cánh gỗ"),
    ("GLASS", "Cánh kính"),
)

ROUNDED_STYLE_LABELS: Tuple[Tuple[str, str], ...] = (
    ("SOLID_FULL", "Bo cong đặc nền → trần"),
    ("CUTOUT_MID", "Bo cong hở ở giữa"),
)

ROUNDED_LOWER_MODE_LABELS: Tuple[Tuple[str, str], ...] = (
    ("HINGED_BEVELED", "Cánh mở khe 25 vát"),
    ("DRAWERS_3", "3 ngăn kéo"),
)

_AUDIT_LEVEL_LABELS: Dict[str, str] = {
    "CONFIRM_REQUIRED": "Cần xác nhận",
    "BLOCK": "Chặn kỹ thuật",
    "WARN": "Cảnh báo",
    "OK": "OK",
}

_MODULE_ROLES: Tuple[str, ...] = (
    "HANGING_LONG",
    "HANGING_SHORT",
    "SHELVES",
    "OPEN_SHELF",
    "ROUNDED_END_SHELF",
)
_DOOR_MATERIALS: Tuple[str, ...] = ("WOOD", "GLASS")

DARK_PANEL_QSS: str = """
QDialog, QWidget {
    background-color: #2b2d30;
    color: #e8eaed;
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 9pt;
}
QGroupBox {
    border: 1px solid #45494e;
    border-radius: 4px;
    margin-top: 10px;
    padding-top: 8px;
    font-weight: bold;
    color: #93c5fd;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: #93c5fd;
}
QPushButton {
    background-color: #3c4046;
    color: #f3f4f6;
    border: 1px solid #565b63;
    border-radius: 4px;
    padding: 6px 12px;
}
QPushButton:hover {
    background-color: #4b5058;
}
QPushButton:pressed {
    background-color: #2f3338;
}
QPushButton:disabled {
    background-color: #323539;
    color: #7b8088;
}
QPushButton#primaryButton {
    background-color: #2563eb;
    color: #ffffff;
    border: 1px solid #3b82f6;
    font-weight: bold;
}
QPushButton#primaryButton:hover {
    background-color: #1d4ed8;
}
QPushButton#accentButton {
    background-color: #0f766e;
    color: #ffffff;
    border: 1px solid #14b8a6;
}
QPushButton#accentButton:hover {
    background-color: #115e59;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget, QTableWidget {
    background-color: #1e2022;
    color: #f3f4f6;
    border: 1px solid #4a4e54;
    border-radius: 3px;
    padding: 3px 6px;
}
QComboBox QAbstractItemView {
    background-color: #1e2022;
    color: #f3f4f6;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
}
QHeaderView::section {
    background-color: #35383d;
    color: #e5e7eb;
    border: 1px solid #4a4e54;
    padding: 4px 6px;
    font-weight: bold;
}
QTabWidget::pane {
    border: 1px solid #45494e;
    background-color: #2b2d30;
}
QTabBar::tab {
    background-color: #35383d;
    color: #cbd5e1;
    border: 1px solid #4a4e54;
    padding: 6px 12px;
    margin-right: 2px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
}
QTabBar::tab:selected {
    background-color: #2563eb;
    color: #ffffff;
    font-weight: bold;
}
QCheckBox {
    color: #e8eaed;
    spacing: 6px;
}
"""


def _split_exact_widths(usable_w: float, count: int) -> List[float]:
    n = max(1, int(count))
    base = round(usable_w / n, 1)
    widths = [base for _ in range(n - 1)]
    last = round(usable_w - sum(widths), 6)
    widths.append(last)
    return widths


def _split_weighted_widths(usable_w: float, weights: List[float]) -> List[float]:
    if not weights:
        return []
    total_wt = sum(weights)
    if total_wt <= 0.0:
        return _split_exact_widths(usable_w, len(weights))
    widths: List[float] = []
    for wt in weights[:-1]:
        widths.append(round(usable_w * wt / total_wt, 1))
    last = round(usable_w - sum(widths), 6)
    widths.append(last)
    return widths


def _auto_fix_hinged_door_count(row: Dict[str, Any]) -> None:
    role_u = str(row.get("role", "")).strip().upper()
    if role_u in ("OPEN_SHELF", "ROUNDED_END_SHELF"):
        return
    door_type_u = str(row.get("door_type", "HINGED")).strip().upper()
    if door_type_u == "SLIDING":
        return
    w_val = float(row.get("width", 0.0))
    dc = int(row.get("door_count", 0) or 0)
    if dc == 1 and w_val > 650.0:
        row["door_count"] = 2
    elif dc == 2 and w_val < 520.0:
        row["door_count"] = 1


def rebalance_module_widths(
    rows: List[Dict[str, Any]],
    total_width: float,
    left_filler: float = 0.0,
    right_filler: float = 0.0,
    edited_index: Optional[int] = None,
    equal_door_width: bool = True,
) -> List[Dict[str, Any]]:
    """Tự cân khoang giữa khớp 100% usable_w, hỗ trợ giữ khoang vừa sửa và chia đều bản rộng cánh."""
    result = [copy.deepcopy(r) for r in rows]
    if not result:
        return result

    lf = max(0.0, float(left_filler))
    rf = max(0.0, float(right_filler))
    usable_w = max(0.0, float(total_width) - lf - rf)

    if edited_index is not None and 0 <= int(edited_index) < len(result):
        ed_idx = int(edited_index)
        target_indices = [
            i
            for i, r in enumerate(result)
            if (not bool(r.get("locked", False))) and (i != ed_idx)
        ]
        if not target_indices:
            if not bool(result[ed_idx].get("locked", False)):
                _auto_fix_hinged_door_count(result[ed_idx])
            return result

        fixed_sum = sum(
            float(result[i].get("width", 0.0))
            for i in range(len(result))
            if i not in target_indices
        )
        remaining = max(1.0, usable_w - fixed_sum)
        if equal_door_width:
            weights = [
                float(max(1, int(result[i].get("door_count", 0) or 0)))
                for i in target_indices
            ]
            new_widths = _split_weighted_widths(remaining, weights)
        else:
            new_widths = _split_exact_widths(remaining, len(target_indices))

        for idx, w_val in zip(target_indices, new_widths):
            result[idx]["width"] = w_val

        for i in range(len(result)):
            if not bool(result[i].get("locked", False)):
                _auto_fix_hinged_door_count(result[i])
        return result

    unlocked_indices = [i for i, r in enumerate(result) if not bool(r.get("locked", False))]
    if not unlocked_indices:
        return result

    fixed_sum = sum(
        float(r.get("width", 0.0)) for r in result if bool(r.get("locked", False))
    )
    remaining = max(1.0, usable_w - fixed_sum)

    if equal_door_width:
        dcs = [max(1, int(result[i].get("door_count", 0) or 0)) for i in unlocked_indices]
        total_dc = sum(dcs)
        if total_dc > 0 and (remaining / total_dc) > 650.0:
            for i in unlocked_indices:
                role_u = str(result[i].get("role", "")).strip().upper()
                dt_u = str(result[i].get("door_type", "HINGED")).strip().upper()
                if (
                    role_u not in ("OPEN_SHELF", "ROUNDED_END_SHELF")
                    and dt_u != "SLIDING"
                    and int(result[i].get("door_count", 0) or 0) == 1
                ):
                    result[i]["door_count"] = 2
                    total_dc += 1
                    if (remaining / total_dc) <= 650.0:
                        break
        weights = [
            float(max(1, int(result[i].get("door_count", 0) or 0)))
            for i in unlocked_indices
        ]
        new_widths = _split_weighted_widths(remaining, weights)
    else:
        new_widths = _split_exact_widths(remaining, len(unlocked_indices))

    for idx, w_val in zip(unlocked_indices, new_widths):
        result[idx]["width"] = w_val
        _auto_fix_hinged_door_count(result[idx])
    return result


def flip_wardrobe_left_right(
    rows: List[Dict[str, Any]],
    left_filler: float,
    right_filler: float,
) -> Tuple[List[Dict[str, Any]], float, float]:
    """Đảo vế Trái <-> Phải: đảo ngược thứ tự khoang (đánh lại M1..Mn) và hoán đổi nẹp trái/phải."""
    flipped = [copy.deepcopy(r) for r in reversed(rows)]
    for idx, row in enumerate(flipped, start=1):
        row["id"] = f"M{idx}"
    return flipped, float(right_filler), float(left_filler)


def build_combinatorial_wardrobe_rows(
    total_width: float,
    left_end: str,
    left_end_w: float,
    mid_count: int,
    mid_door_mode: str,
    glass_bays: int,
    right_end: str,
    right_end_w: float,
    door_type: str = "HINGED",
    left_filler: float = 0.0,
    right_filler: float = 0.0,
) -> List[Dict[str, Any]]:
    """Tạo tổ hợp khoang đầy đủ (đầu trái/phải khóa cứng + 2/3/4 khoang giữa tự cân + cánh kính)."""
    le = str(left_end or "NONE").strip().upper()
    re = str(right_end or "NONE").strip().upper()
    mc = max(1, min(6, int(mid_count)))
    dm = str(mid_door_mode or "AUTO").strip().upper()
    gb = max(0, min(mc, int(glass_bays)))
    dt = str(door_type or "HINGED").strip().upper()

    rows: List[Dict[str, Any]] = []
    if le in ("OPEN_SHELF", "ROUNDED_END_SHELF"):
        rows.append(
            {
                "id": "",
                "width": max(150.0, float(left_end_w)),
                "role": le,
                "door_material": "WOOD",
                "door_count": 0,
                "inner_drawers": 0,
                "outer_drawers": 0,
                "door_type": dt,
                "locked": True,
            }
        )

    role_cycle_map: Dict[int, List[str]] = {
        1: ["HANGING_LONG"],
        2: ["HANGING_SHORT", "HANGING_LONG"],
        3: ["HANGING_LONG", "HANGING_SHORT", "SHELVES"],
        4: ["HANGING_LONG", "HANGING_SHORT", "SHELVES", "HANGING_LONG"],
    }
    base_roles = role_cycle_map.get(mc) or [
        ("HANGING_LONG", "HANGING_SHORT", "SHELVES")[i % 3] for i in range(mc)
    ]

    mid_rows: List[Dict[str, Any]] = []
    for i in range(mc):
        is_glass = i >= (mc - gb)
        mid_rows.append(
            {
                "id": "",
                "width": 800.0,
                "role": base_roles[i],
                "door_material": "GLASS" if is_glass else "WOOD",
                "door_count": 2,
                "inner_drawers": 2 if (is_glass or (gb == 0 and i == 1)) else 0,
                "outer_drawers": 0,
                "door_type": dt,
                "locked": False,
            }
        )
    rows.extend(mid_rows)

    if re in ("OPEN_SHELF", "ROUNDED_END_SHELF"):
        rows.append(
            {
                "id": "",
                "width": max(150.0, float(right_end_w)),
                "role": re,
                "door_material": "WOOD",
                "door_count": 0,
                "inner_drawers": 0,
                "outer_drawers": 0,
                "door_type": dt,
                "locked": True,
            }
        )

    rows = rebalance_module_widths(
        rows,
        total_width=total_width,
        left_filler=left_filler,
        right_filler=right_filler,
    )

    for idx, r in enumerate(rows, start=1):
        r["id"] = f"M{idx}"
        if r.get("role") in ("OPEN_SHELF", "ROUNDED_END_SHELF"):
            r["door_count"] = 0
        elif dt == "SLIDING":
            r["door_count"] = 1
        elif dm == "1_DOOR":
            r["door_count"] = 1
        elif dm == "2_DOORS":
            r["door_count"] = 2
        else:
            r["door_count"] = 1 if float(r["width"]) <= 550.0 else 2

    return rows


def build_preset_template_spec(
    template_key: str,
    total_width: float,
    depth: float = 600.0,
    height: float = 2600.0,
    left_filler: float = 0.0,
    right_filler: float = 0.0,
    has_upper: bool = True,
    upper_door_style: str = "BEVELED_45",
) -> Dict[str, Any]:
    """Tạo cấu hình mẫu nhanh kiểu Dynamic Block CAD khớp chính xác chiều rộng khả dụng."""
    key = str(template_key or "STD_3BAY").strip().upper()
    lf = max(0.0, float(left_filler))
    rf = max(0.0, float(right_filler))
    usable_w = max(400.0, float(total_width) - lf - rf)
    style = str(upper_door_style or "BEVELED_45").strip().upper()

    if key == "SHOWROOM_4BAY":
        door_type = "HINGED"
        w_open = min(400.0, round(usable_w * 0.2, 1))
        w_round = min(250.0, round(usable_w * 0.15, 1))
        rem_w = max(200.0, usable_w - w_open - w_round)
        mid_widths = _split_exact_widths(rem_w, 2)
        bay_defs = [
            ("OPEN_SHELF", "WOOD", 0, 0),
            ("HANGING_SHORT", "WOOD", 0, 0),
            ("HANGING_LONG", "GLASS", 2, 0),
            ("ROUNDED_END_SHELF", "WOOD", 0, 0),
        ]
        widths = [w_open, mid_widths[0], mid_widths[1], w_round]
    elif key == "GLASS_3BAY":
        door_type = "HINGED"
        bay_defs = [
            ("HANGING_LONG", "WOOD", 0, 0),
            ("HANGING_SHORT", "GLASS", 2, 0),
            ("SHELVES", "WOOD", 0, 0),
        ]
        widths = _split_exact_widths(usable_w, len(bay_defs))
    elif key == "MASTER_4BAY":
        door_type = "HINGED"
        bay_defs = [
            ("HANGING_LONG", "WOOD", 0, 0),
            ("HANGING_SHORT", "WOOD", 2, 0),
            ("SHELVES", "WOOD", 0, 0),
            ("HANGING_LONG", "GLASS", 0, 0),
        ]
        widths = _split_exact_widths(usable_w, len(bay_defs))
    elif key == "SLIDING_2BAY":
        door_type = "SLIDING"
        bay_defs = [
            ("HANGING_LONG", "WOOD", 2, 0),
            ("SHELVES", "WOOD", 2, 0),
        ]
        widths = _split_exact_widths(usable_w, len(bay_defs))
    elif key == "OUTER_DRW_3BAY":
        door_type = "HINGED"
        bay_defs = [
            ("HANGING_LONG", "WOOD", 0, 0),
            ("HANGING_SHORT", "WOOD", 0, 2),
            ("SHELVES", "WOOD", 0, 2),
        ]
        widths = _split_exact_widths(usable_w, len(bay_defs))
    else:
        door_type = "HINGED"
        bay_defs = [
            ("HANGING_LONG", "WOOD", 0, 0),
            ("HANGING_SHORT", "WOOD", 2, 0),
            ("SHELVES", "WOOD", 0, 0),
        ]
        widths = _split_exact_widths(usable_w, len(bay_defs))

    modules: List[Dict[str, Any]] = []
    for idx, ((role, mat, inner_drw, outer_drw), bw) in enumerate(zip(bay_defs, widths), start=1):
        if role in ("OPEN_SHELF", "ROUNDED_END_SHELF"):
            door_count = 0
        elif door_type == "SLIDING":
            door_count = 1
        else:
            door_count = 1 if bw <= 550.0 else 2
        modules.append(
            {
                "id": f"M{idx}",
                "segment_id": "SEG_A",
                "tier": "FULL",
                "role": role,
                "width": bw,
                "door_count": door_count,
                "door_material": mat,
                "inner_drawers": inner_drw,
                "module_overrides": {
                    "outer_drawers": outer_drw,
                    "door_type": door_type,
                },
            }
        )

    return {
        "template_key": key,
        "door_type": door_type,
        "upper_cabinet_enabled": bool(has_upper),
        "upper_door_style": style,
        "left_wall_filler": lf,
        "right_wall_filler": rf,
        "total_width": float(total_width),
        "depth": float(depth),
        "height": float(height),
        "modules": modules,
    }


def apply_module_rows_to_spec(
    spec: Dict[str, Any],
    rows: List[Dict[str, Any]],
    door_type: str,
    left_filler: float,
    right_filler: float,
    has_upper: bool,
    upper_door_style: str,
    rounded_radius: float = 120.0,
    rounded_style: str = "SOLID_FULL",
    rounded_lower_height: float = 850.0,
    rounded_lower_mode: str = "HINGED_BEVELED",
) -> Dict[str, Any]:
    """Cập nhật bản sao CabinetSpec từ bảng khoang Dynamic Block."""
    updated = copy.deepcopy(spec) if isinstance(spec, dict) else {}
    placement = updated.get("placement") or {}
    segments = placement.get("segments") or []
    seg_id = "SEG_A"
    if isinstance(segments, list) and segments and isinstance(segments[0], dict):
        seg_id = str(segments[0].get("id") or "SEG_A")

    dt = str(door_type or "HINGED").strip().upper()
    style = str(upper_door_style or "BEVELED_45").strip().upper()
    r_style_default = str(rounded_style or "SOLID_FULL").strip().upper() or "SOLID_FULL"
    r_mode_default = str(rounded_lower_mode or "HINGED_BEVELED").strip().upper() or "HINGED_BEVELED"

    new_modules: List[Dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            continue
        width = max(100.0, float(row.get("width", 800.0)))
        role = str(row.get("role", "HANGING_LONG")).strip().upper() or "HANGING_LONG"
        door_mat = str(row.get("door_material", "WOOD")).strip().upper() or "WOOD"
        door_count = max(0, int(row.get("door_count", 2)))
        inner_drw = max(0, int(row.get("inner_drawers", 0)))
        outer_drw = max(0, int(row.get("outer_drawers", 0)))
        row_dt = str(row.get("door_type") or dt).strip().upper()
        mod_ov: Dict[str, Any] = {
            "outer_drawers": outer_drw,
            "door_type": row_dt,
        }
        if role == "ROUNDED_END_SHELF":
            mod_ov["rounded_radius"] = float(row.get("rounded_radius", rounded_radius))
            mod_ov["rounded_style"] = (
                str(row.get("rounded_style", r_style_default)).strip().upper() or "SOLID_FULL"
            )
            mod_ov["rounded_lower_height"] = float(
                row.get("rounded_lower_height", rounded_lower_height)
            )
            mod_ov["rounded_lower_mode"] = (
                str(row.get("rounded_lower_mode", r_mode_default)).strip().upper()
                or "HINGED_BEVELED"
            )
        new_modules.append(
            {
                "id": f"M{idx}",
                "segment_id": seg_id,
                "tier": "FULL",
                "role": role,
                "width": width,
                "door_count": door_count,
                "door_material": door_mat,
                "inner_drawers": inner_drw,
                "module_overrides": mod_ov,
            }
        )

    if new_modules:
        updated["modules"] = new_modules

    lf = max(0.0, float(left_filler))
    rf = max(0.0, float(right_filler))
    overrides = dict(updated.get("overrides") or {})
    overrides["door_type"] = dt
    overrides["left_wall_filler"] = lf
    overrides["right_wall_filler"] = rf
    overrides["upper_door_style"] = style
    if not has_upper:
        overrides["upper_cabinet_height"] = 0.0
        overrides["top_filler"] = 0.0
    else:
        if overrides.get("upper_cabinet_height") == 0.0:
            overrides.pop("upper_cabinet_height", None)
        if overrides.get("top_filler") == 0.0:
            overrides.pop("top_filler", None)
    updated["overrides"] = overrides

    if new_modules and isinstance(segments, list) and segments and isinstance(segments[0], dict):
        new_total_len = round(sum(float(m["width"]) for m in new_modules) + lf + rf, 3)
        old_len = float(segments[0].get("length", new_total_len))
        if abs(new_total_len - old_len) > 0.1:
            segments[0]["length"] = new_total_len
            placement["wall_polyline"] = [[0.0, 0.0], [new_total_len, 0.0]]
            updated["placement"] = placement

    return updated


def format_resize_delta_text(
    old_size: Optional[Tuple[float, float, float]],
    target_size: Tuple[float, float, float],
) -> str:
    """Định dạng chuỗi hiển thị chênh lệch ΔW / ΔD / ΔH cho Smart Resize."""
    if old_size is None:
        return "Chênh lệch: chưa đọc mẫu gốc"
    dw = float(target_size[0]) - float(old_size[0])
    dd = float(target_size[1]) - float(old_size[1])
    dh = float(target_size[2]) - float(old_size[2])
    return f"Chênh lệch: ΔW = {dw:+.1f} mm | ΔD = {dd:+.1f} mm | ΔH = {dh:+.1f} mm"


def encode_reference_image(file_path: str) -> Tuple[str, str]:
    """Đọc ảnh mẫu (.jpg/.jpeg/.png/.webp, <= 10MB) và trả về (base64_ascii, mime_type)."""
    path = Path(str(file_path))
    if not path.is_file():
        raise ValueError(f"Không tìm thấy tệp ảnh mẫu: '{file_path}'.")

    ext = path.suffix.lower()
    if ext not in _ALLOWED_REF_IMAGE_EXTS:
        raise ValueError(
            f"Định dạng ảnh '{ext or '(không có)'}' không được hỗ trợ. "
            "Chỉ chấp nhận .jpg, .jpeg, .png, .webp."
        )

    size_bytes = path.stat().st_size
    if size_bytes <= 0:
        raise ValueError("Tệp ảnh mẫu rỗng (0 byte).")
    if size_bytes > _MAX_REF_IMAGE_BYTES:
        raise ValueError(
            f"Ảnh mẫu quá lớn ({size_bytes / (1024 * 1024):.1f} MB). Giới hạn tối đa là 10 MB."
        )

    raw_bytes = path.read_bytes()
    encoded = base64.b64encode(raw_bytes).decode("ascii")
    mime_type = _EXT_TO_MIME.get(ext, "image/jpeg")
    return encoded, mime_type


def can_build_compiled(
    compiled: Optional[Dict[str, Any]],
    confirmed_codes: Optional[List[str]] = None,
) -> Tuple[bool, str]:
    """Kiểm tra điều kiện dựng 3ds Max theo trạng thái kiểm toán 3 cấp."""
    if compiled is None:
        return False, "Chưa có dữ liệu thiết kế để dựng."

    audit = compiled.get("audit_report") or {}
    status = str(audit.get("status", "OK")).upper()
    if status == "BLOCK":
        return False, "Bị chặn bởi lỗi Đỏ (BLOCK). Hãy sửa thông số trước khi dựng."

    pending = compiled.get("pending_confirmations") or []
    confirmed_set = set(confirmed_codes or [])
    unconfirmed = [code for code in pending if code not in confirmed_set]
    if unconfirmed:
        return False, "Còn mục cảnh báo Cam (CONFIRM_REQUIRED) chưa được xác nhận."

    return True, "Sẵn sàng dựng vào 3ds Max."


def _get_max_runtime() -> Any:
    if pymxs is None:
        raise RuntimeError("pymxs không khả dụng ngoài môi trường 3ds Max 2023.")
    return pymxs.runtime


def _is_qt_widget_alive(widget: Any) -> bool:
    if widget is None:
        return False
    try:
        widget.isVisible()
        return True
    except RuntimeError:
        return False


if QtWidgets is not None and QtCore is not None:

    class MocBuilderPanel(QtWidgets.QDialog):
        """Bảng điều khiển MỘC 3ds Max 2023 & Corona 9 Builder (Singleton)."""

        def __init__(
            self,
            server_url: str = DEFAULT_SERVER_URL,
            parent: Any = None,
        ) -> None:
            super().__init__(parent)
            self.setWindowTitle("MỘC — 3ds Max 2023 & Corona 9 Builder (v5.5.1)")
            self.setMinimumSize(1020, 580)
            self.resize(1240, 680)

            self._current_spec: Optional[Dict[str, Any]] = None
            self._current_compiled: Optional[Dict[str, Any]] = None
            self._editing_root_node: Any = None
            self._active_workers: List[Any] = []
            self._confirm_checkboxes: Dict[str, Any] = {}
            self._ref_image_base64: Optional[str] = None
            self._ref_image_mime: str = "image/jpeg"
            self._resize_source_nodes: List[Any] = []
            self._resize_origin_size: Optional[Tuple[float, float, float]] = None
            self._syncing_table: bool = False
            self._is_rebalancing: bool = False

            self.setStyleSheet(DARK_PANEL_QSS)
            self._build_ui(server_url)

        def _build_ui(self, server_url: str) -> None:
            root_layout = QtWidgets.QVBoxLayout(self)

            self.main_tabs = QtWidgets.QTabWidget(self)
            root_layout.addWidget(self.main_tabs, 1)

            self.status_label = QtWidgets.QLabel("Chưa kiểm tra kết nối")
            root_layout.addWidget(self.status_label)

            # ===== TAB 1: Tủ Áo Tham Số & AI (2 cột ngang QSplitter) =====
            tab_wardrobe = QtWidgets.QWidget(self)
            tab1_outer_layout = QtWidgets.QHBoxLayout(tab_wardrobe)
            tab1_outer_layout.setContentsMargins(4, 4, 4, 4)

            self.main_splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal, tab_wardrobe)
            left_panel = QtWidgets.QWidget(self.main_splitter)
            tab1_layout = QtWidgets.QVBoxLayout(left_panel)
            tab1_layout.setContentsMargins(2, 2, 4, 2)

            right_panel = QtWidgets.QWidget(self.main_splitter)
            right_layout = QtWidgets.QVBoxLayout(right_panel)
            right_layout.setContentsMargins(4, 2, 2, 2)

            # 1. Thanh kết nối Server
            conn_group = QtWidgets.QGroupBox("Kết nối MỘC API Server")
            conn_layout = QtWidgets.QHBoxLayout(conn_group)

            self.server_url_input = QtWidgets.QLineEdit(server_url)
            self.server_url_input.setPlaceholderText(DEFAULT_SERVER_URL)
            self.btn_health = QtWidgets.QPushButton("Kiểm tra Server")
            self.btn_health.clicked.connect(self._on_check_health)

            self.factory_profile_combo = QtWidgets.QComboBox()
            self.factory_profile_combo.addItem("xuong_mac_dinh")

            conn_layout.addWidget(QtWidgets.QLabel("Địa chỉ máy chủ:"))
            conn_layout.addWidget(self.server_url_input, 2)
            conn_layout.addWidget(self.btn_health)
            conn_layout.addWidget(QtWidgets.QLabel("Xưởng:"))
            conn_layout.addWidget(self.factory_profile_combo, 1)
            tab1_layout.addWidget(conn_group)

            # 2. Thông số tủ áo & mô tả AI
            param_group = QtWidgets.QGroupBox("Thông số Tủ Áo / Yêu cầu AI")
            param_grid = QtWidgets.QGridLayout(param_group)

            self.door_type_combo = QtWidgets.QComboBox()
            for code, vi_label in DOOR_TYPE_LABELS:
                self.door_type_combo.addItem(vi_label, code)

            self.room_name_input = QtWidgets.QLineEdit("PN_MASTER")

            self.left_filler_spin = QtWidgets.QDoubleSpinBox()
            self.left_filler_spin.setRange(0.0, 500.0)
            self.left_filler_spin.setSuffix(" mm")
            self.left_filler_spin.setValue(0.0)
            self.left_filler_spin.valueChanged.connect(self._on_total_width_changed)

            self.right_filler_spin = QtWidgets.QDoubleSpinBox()
            self.right_filler_spin.setRange(0.0, 500.0)
            self.right_filler_spin.setSuffix(" mm")
            self.right_filler_spin.setValue(0.0)
            self.right_filler_spin.valueChanged.connect(self._on_total_width_changed)

            dims_row = QtWidgets.QHBoxLayout()
            self.total_w_spin = QtWidgets.QDoubleSpinBox()
            self.total_w_spin.setRange(400.0, 12000.0)
            self.total_w_spin.setSuffix(" mm")
            self.total_w_spin.setValue(2400.0)
            self.total_w_spin.valueChanged.connect(self._on_total_width_changed)

            self.total_d_spin = QtWidgets.QDoubleSpinBox()
            self.total_d_spin.setRange(300.0, 1200.0)
            self.total_d_spin.setSuffix(" mm")
            self.total_d_spin.setValue(600.0)

            self.total_h_spin = QtWidgets.QDoubleSpinBox()
            self.total_h_spin.setRange(1000.0, 4500.0)
            self.total_h_spin.setSuffix(" mm")
            self.total_h_spin.setValue(2700.0)

            self.btn_read_box_dims = QtWidgets.QPushButton("Đọc từ Box đang chọn")
            self.btn_read_box_dims.clicked.connect(self._on_read_box_dims)

            dims_row.addWidget(QtWidgets.QLabel("W:"))
            dims_row.addWidget(self.total_w_spin)
            dims_row.addWidget(QtWidgets.QLabel("D:"))
            dims_row.addWidget(self.total_d_spin)
            dims_row.addWidget(QtWidgets.QLabel("H:"))
            dims_row.addWidget(self.total_h_spin)
            dims_row.addWidget(self.btn_read_box_dims)

            self.prompt_input = QtWidgets.QLineEdit()
            self.prompt_input.setPlaceholderText(
                "Mô tả tiếng Việt cho AI (vd: Tủ áo 3 khoang, 1 khoang cánh kính, 2 ngăn kéo trong)..."
            )

            param_grid.addWidget(QtWidgets.QLabel("Loại cánh:"), 0, 0)
            param_grid.addWidget(self.door_type_combo, 0, 1)
            param_grid.addWidget(QtWidgets.QLabel("Tên phòng:"), 0, 2)
            param_grid.addWidget(self.room_name_input, 0, 3)

            param_grid.addWidget(QtWidgets.QLabel("Nẹp tường trái:"), 1, 0)
            param_grid.addWidget(self.left_filler_spin, 1, 1)
            param_grid.addWidget(QtWidgets.QLabel("Nẹp tường phải:"), 1, 2)
            param_grid.addWidget(self.right_filler_spin, 1, 3)

            param_grid.addWidget(QtWidgets.QLabel("Kích thước tổng (mm):"), 2, 0)
            param_grid.addLayout(dims_row, 2, 1, 1, 3)

            param_grid.addWidget(QtWidgets.QLabel("Yêu cầu AI:"), 3, 0)
            param_grid.addWidget(self.prompt_input, 3, 1, 1, 3)

            img_row = QtWidgets.QHBoxLayout()
            self.btn_choose_image = QtWidgets.QPushButton("Chọn ảnh mẫu")
            self.btn_choose_image.setMinimumHeight(28)
            self.btn_choose_image.clicked.connect(self._on_choose_reference_image)

            self.btn_clear_image = QtWidgets.QPushButton("Xóa ảnh")
            self.btn_clear_image.setMinimumHeight(28)
            self.btn_clear_image.clicked.connect(self._on_clear_reference_image)

            self.ref_image_label = QtWidgets.QLabel("Chưa đính kèm ảnh mẫu")

            img_row.addWidget(self.btn_choose_image)
            img_row.addWidget(self.btn_clear_image)
            img_row.addWidget(self.ref_image_label, 1)
            param_grid.addWidget(QtWidgets.QLabel("Ảnh mẫu AI:"), 4, 0)
            param_grid.addLayout(img_row, 4, 1, 1, 3)
            tab1_layout.addWidget(param_group)

            # 2b. Cấu hình nhanh theo từng khoang (Không tốn AI)
            dyn_group = QtWidgets.QGroupBox("Cấu hình nhanh theo từng khoang (Không tốn AI)")
            dyn_layout = QtWidgets.QVBoxLayout(dyn_group)

            tpl_row = QtWidgets.QHBoxLayout()
            self.preset_template_combo = QtWidgets.QComboBox()
            for tpl_key, tpl_label in PRESET_TEMPLATES:
                self.preset_template_combo.addItem(tpl_label, tpl_key)

            self.btn_apply_template = QtWidgets.QPushButton("Nạp mẫu")
            self.btn_apply_template.clicked.connect(self._on_apply_preset_template)

            self.upper_cabinet_cb = QtWidgets.QCheckBox("Tủ kịch trần")
            self.upper_cabinet_cb.setChecked(True)

            self.upper_door_style_combo = QtWidgets.QComboBox()
            for code, vi_label in UPPER_DOOR_STYLE_LABELS:
                self.upper_door_style_combo.addItem(vi_label, code)

            tpl_row.addWidget(QtWidgets.QLabel("Mẫu nhanh:"))
            tpl_row.addWidget(self.preset_template_combo, 2)
            tpl_row.addWidget(self.btn_apply_template)
            tpl_row.addWidget(self.upper_cabinet_cb)
            tpl_row.addWidget(QtWidgets.QLabel("Cánh trên:"))
            tpl_row.addWidget(self.upper_door_style_combo)
            dyn_layout.addLayout(tpl_row)

            # Hàng bộ tạo tổ hợp đầy đủ
            combo_row = QtWidgets.QHBoxLayout()
            self.combo_left_end = QtWidgets.QComboBox()
            for code, lbl in (
                ("NONE", "Không"),
                ("OPEN_SHELF", "Hộc hở"),
                ("ROUNDED_END_SHELF", "Bo cong"),
            ):
                self.combo_left_end.addItem(lbl, code)
            self.combo_left_w_spin = QtWidgets.QDoubleSpinBox()
            self.combo_left_w_spin.setRange(150.0, 1000.0)
            self.combo_left_w_spin.setValue(400.0)

            self.combo_mid_count = QtWidgets.QComboBox()
            for n_mid in (2, 3, 4):
                self.combo_mid_count.addItem(f"{n_mid} khoang", n_mid)

            self.combo_mid_door_mode = QtWidgets.QComboBox()
            for code, lbl in (("AUTO", "Tự động"), ("1_DOOR", "1 cánh"), ("2_DOORS", "2 cánh")):
                self.combo_mid_door_mode.addItem(lbl, code)

            self.combo_glass_bays = QtWidgets.QComboBox()
            for n_gl in (0, 1, 2):
                self.combo_glass_bays.addItem(f"{n_gl} kính", n_gl)

            self.combo_right_end = QtWidgets.QComboBox()
            for code, lbl in (
                ("NONE", "Không"),
                ("OPEN_SHELF", "Hộc hở"),
                ("ROUNDED_END_SHELF", "Bo cong"),
            ):
                self.combo_right_end.addItem(lbl, code)
            self.combo_right_w_spin = QtWidgets.QDoubleSpinBox()
            self.combo_right_w_spin.setRange(150.0, 1000.0)
            self.combo_right_w_spin.setValue(250.0)

            self.btn_build_combo = QtWidgets.QPushButton("Tạo tổ hợp / Xem 2D")
            self.btn_build_combo.setObjectName("accentButton")
            self.btn_build_combo.clicked.connect(self._on_build_combinatorial)

            combo_row.addWidget(QtWidgets.QLabel("Đầu trái:"))
            combo_row.addWidget(self.combo_left_end)
            combo_row.addWidget(self.combo_left_w_spin)
            combo_row.addWidget(QtWidgets.QLabel("Giữa:"))
            combo_row.addWidget(self.combo_mid_count)
            combo_row.addWidget(self.combo_mid_door_mode)
            combo_row.addWidget(self.combo_glass_bays)
            combo_row.addWidget(QtWidgets.QLabel("Đầu phải:"))
            combo_row.addWidget(self.combo_right_end)
            combo_row.addWidget(self.combo_right_w_spin)
            combo_row.addWidget(self.btn_build_combo)
            dyn_layout.addLayout(combo_row)

            # Hàng tùy chọn Khối Bo Cong đầu hồi
            rounded_row = QtWidgets.QHBoxLayout()
            self.rounded_radius_spin = QtWidgets.QDoubleSpinBox()
            self.rounded_radius_spin.setRange(30.0, 250.0)
            self.rounded_radius_spin.setSuffix(" mm")
            self.rounded_radius_spin.setValue(120.0)
            self.rounded_radius_spin.valueChanged.connect(self._on_rounded_option_changed)

            self.rounded_style_combo = QtWidgets.QComboBox()
            for code, lbl in ROUNDED_STYLE_LABELS:
                self.rounded_style_combo.addItem(lbl, code)
            self.rounded_style_combo.currentIndexChanged.connect(self._on_rounded_option_changed)

            self.rounded_lower_h_spin = QtWidgets.QDoubleSpinBox()
            self.rounded_lower_h_spin.setRange(400.0, 1000.0)
            self.rounded_lower_h_spin.setSuffix(" mm")
            self.rounded_lower_h_spin.setValue(850.0)
            self.rounded_lower_h_spin.valueChanged.connect(self._on_rounded_option_changed)

            self.rounded_lower_mode_combo = QtWidgets.QComboBox()
            for code, lbl in ROUNDED_LOWER_MODE_LABELS:
                self.rounded_lower_mode_combo.addItem(lbl, code)
            self.rounded_lower_mode_combo.currentIndexChanged.connect(self._on_rounded_option_changed)

            rounded_row.addWidget(QtWidgets.QLabel("Bán kính bo R:"))
            rounded_row.addWidget(self.rounded_radius_spin)
            rounded_row.addWidget(QtWidgets.QLabel("Kiểu bo cong:"))
            rounded_row.addWidget(self.rounded_style_combo, 1)
            rounded_row.addWidget(QtWidgets.QLabel("Đáy đặc:"))
            rounded_row.addWidget(self.rounded_lower_h_spin)
            rounded_row.addWidget(QtWidgets.QLabel("Kiểu đáy:"))
            rounded_row.addWidget(self.rounded_lower_mode_combo, 1)
            dyn_layout.addLayout(rounded_row)

            self.module_table = QtWidgets.QTableWidget(0, 8)
            self.module_table.setHorizontalHeaderLabels(
                ["Khoang", "Rộng (mm)", "Công năng", "Cánh", "Số cánh", "NK trong", "NK ngoài", "Khóa"]
            )
            self.module_table.setMinimumHeight(210)
            self.module_table.verticalHeader().setVisible(False)
            header = self.module_table.horizontalHeader()
            header.setStretchLastSection(False)
            header.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
            self.module_table.setColumnWidth(0, 62)
            self.module_table.setColumnWidth(1, 90)
            self.module_table.setColumnWidth(3, 95)
            self.module_table.setColumnWidth(4, 65)
            self.module_table.setColumnWidth(5, 68)
            self.module_table.setColumnWidth(6, 68)
            self.module_table.setColumnWidth(7, 48)
            dyn_layout.addWidget(self.module_table, 1)

            mod_btn_row = QtWidgets.QHBoxLayout()
            self.btn_add_module = QtWidgets.QPushButton("+ Thêm khoang")
            self.btn_add_module.clicked.connect(self._on_add_module_row)

            self.btn_remove_module = QtWidgets.QPushButton("- Xóa khoang")
            self.btn_remove_module.clicked.connect(self._on_remove_module_row)

            self.btn_flip_lr = QtWidgets.QPushButton("Đảo vế Trái ↔ Phải")
            self.btn_flip_lr.clicked.connect(self._on_flip_left_right)

            self.width_sum_label = QtWidgets.QLabel("Tổng khoang: 0 / W tổng: 2400 mm")

            self.btn_apply_modules_2d = QtWidgets.QPushButton("Áp dụng vào bản vẽ 2D")
            self.btn_apply_modules_2d.setObjectName("accentButton")
            self.btn_apply_modules_2d.clicked.connect(self._on_apply_modules_to_2d)

            mod_btn_row.addWidget(self.btn_add_module)
            mod_btn_row.addWidget(self.btn_remove_module)
            mod_btn_row.addWidget(self.btn_flip_lr)
            mod_btn_row.addWidget(self.width_sum_label)
            mod_btn_row.addStretch(1)
            mod_btn_row.addWidget(self.btn_apply_modules_2d)
            dyn_layout.addLayout(mod_btn_row)
            tab1_layout.addWidget(dyn_group, 1)

            # 3. Cụm nút hành động chính
            btn_layout = QtWidgets.QHBoxLayout()
            self.btn_preset = QtWidgets.QPushButton("Tạo mẫu chuẩn")
            self.btn_ai_plan = QtWidgets.QPushButton("AI Thiết Kế")
            self.btn_ai_plan.setObjectName("accentButton")
            self.btn_edit_cabinet = QtWidgets.QPushButton("Sửa Tủ")
            self.btn_update_audit = QtWidgets.QPushButton("Cập Nhật")
            self.btn_build_max = QtWidgets.QPushButton("Dựng 3ds Max")
            self.btn_build_max.setObjectName("primaryButton")
            self.btn_export_skp = QtWidgets.QPushButton("Xuất SketchUp ABF")
            self.btn_export_skp.setObjectName("accentButton")

            for btn in (
                self.btn_preset,
                self.btn_ai_plan,
                self.btn_edit_cabinet,
                self.btn_update_audit,
                self.btn_build_max,
                self.btn_export_skp,
            ):
                btn.setMinimumHeight(34)

            self.btn_preset.clicked.connect(self._on_preset_compile)
            self.btn_ai_plan.clicked.connect(self._on_ai_plan)
            self.btn_edit_cabinet.clicked.connect(self._on_edit_selected_cabinet)
            self.btn_update_audit.clicked.connect(self._on_update_audit)
            self.btn_build_max.clicked.connect(self._on_build_in_max)
            self.btn_export_skp.clicked.connect(self._on_export_skp_abf)

            btn_layout.addWidget(self.btn_preset)
            btn_layout.addWidget(self.btn_ai_plan)
            btn_layout.addWidget(self.btn_edit_cabinet)
            btn_layout.addWidget(self.btn_update_audit)
            btn_layout.addWidget(self.btn_build_max)
            btn_layout.addWidget(self.btn_export_skp)
            tab1_layout.addLayout(btn_layout)

            # 4. Cột phải: Xem trước 2D (3 Tab: Mặt đứng cánh / Mặt cắt trong / Mặt bằng)
            elev_group = QtWidgets.QGroupBox("Xem trước 2D (Mặt đứng / Mặt cắt trong / Mặt bằng)")
            elev_layout = QtWidgets.QVBoxLayout(elev_group)
            self.preview_tabs = QtWidgets.QTabWidget(self)
            self.elevation_front_view = ElevationView(self)
            self.elevation_section_view = ElevationView(self)
            self.elevation_plan_view = ElevationView(self)
            self.elevation_view = self.elevation_front_view
            self.preview_tabs.addTab(self.elevation_front_view, "Mặt đứng cánh")
            self.preview_tabs.addTab(self.elevation_section_view, "Mặt cắt trong")
            self.preview_tabs.addTab(self.elevation_plan_view, "Mặt bằng (Cắt ngang)")
            elev_layout.addWidget(self.preview_tabs)
            right_layout.addWidget(elev_group, 3)

            # 5. Cột phải: Kiểm toán 3 cấp & Checkbox xác nhận mục Cam
            audit_group = QtWidgets.QGroupBox("Kiểm toán Thiết kế 3 Cấp (Vàng / Cam / Đỏ)")
            audit_layout = QtWidgets.QVBoxLayout(audit_group)
            self.audit_list = QtWidgets.QListWidget()
            self.audit_list.setMaximumHeight(120)
            audit_layout.addWidget(self.audit_list)

            self.confirm_container = QtWidgets.QWidget()
            self.confirm_layout = QtWidgets.QVBoxLayout(self.confirm_container)
            self.confirm_layout.setContentsMargins(0, 0, 0, 0)
            audit_layout.addWidget(self.confirm_container)
            right_layout.addWidget(audit_group, 1)

            self.main_splitter.addWidget(left_panel)
            self.main_splitter.addWidget(right_panel)
            self.main_splitter.setStretchFactor(0, 6)
            self.main_splitter.setStretchFactor(1, 4)
            self.main_splitter.setSizes([720, 500])
            tab1_outer_layout.addWidget(self.main_splitter)

            self.main_tabs.addTab(tab_wardrobe, "Tủ Áo Tham Số / AI")

            # ===== TAB 2: Co giãn thông minh (Thư viện) =====
            tab_resize = QtWidgets.QWidget(self)
            tab2_layout = QtWidgets.QVBoxLayout(tab_resize)

            src_group = QtWidgets.QGroupBox("1. Chọn mẫu thư viện && Box đích trong 3ds Max")
            src_layout = QtWidgets.QVBoxLayout(src_group)

            src_btn_row = QtWidgets.QHBoxLayout()
            self.btn_resize_read_source = QtWidgets.QPushButton("Đọc mẫu đang chọn")
            self.btn_resize_read_source.setMinimumHeight(34)
            self.btn_resize_read_source.clicked.connect(self._on_resize_read_source)

            self.btn_resize_read_target_box = QtWidgets.QPushButton("Lấy W×D×H từ Box đích")
            self.btn_resize_read_target_box.setMinimumHeight(34)
            self.btn_resize_read_target_box.clicked.connect(self._on_resize_read_target_box)

            src_btn_row.addWidget(self.btn_resize_read_source)
            src_btn_row.addWidget(self.btn_resize_read_target_box)
            src_layout.addLayout(src_btn_row)

            self.resize_origin_label = QtWidgets.QLabel(
                "Chưa đọc mẫu gốc. Chọn Group đóng, MOC_ROOT, hoặc quét chọn các mesh rồi bấm 'Đọc mẫu đang chọn'."
            )
            src_layout.addWidget(self.resize_origin_label)
            tab2_layout.addWidget(src_group)

            dim_group = QtWidgets.QGroupBox("2. Kích thước đích && Số lát cắt giãn")
            dim_grid = QtWidgets.QGridLayout(dim_group)

            self.resize_w_spin = QtWidgets.QDoubleSpinBox()
            self.resize_w_spin.setRange(50.0, 20000.0)
            self.resize_w_spin.setSuffix(" mm")
            self.resize_w_spin.setValue(2400.0)

            self.resize_d_spin = QtWidgets.QDoubleSpinBox()
            self.resize_d_spin.setRange(50.0, 20000.0)
            self.resize_d_spin.setSuffix(" mm")
            self.resize_d_spin.setValue(600.0)

            self.resize_h_spin = QtWidgets.QDoubleSpinBox()
            self.resize_h_spin.setRange(50.0, 20000.0)
            self.resize_h_spin.setSuffix(" mm")
            self.resize_h_spin.setValue(2600.0)

            self.resize_w_spin.valueChanged.connect(self._update_resize_delta_label)
            self.resize_d_spin.valueChanged.connect(self._update_resize_delta_label)
            self.resize_h_spin.valueChanged.connect(self._update_resize_delta_label)

            self.resize_slices_x_spin = QtWidgets.QSpinBox()
            self.resize_slices_x_spin.setRange(1, 6)
            self.resize_slices_x_spin.setValue(1)

            self.resize_slices_y_spin = QtWidgets.QSpinBox()
            self.resize_slices_y_spin.setRange(1, 4)
            self.resize_slices_y_spin.setValue(1)

            self.resize_slices_z_spin = QtWidgets.QSpinBox()
            self.resize_slices_z_spin.setRange(1, 4)
            self.resize_slices_z_spin.setValue(1)

            dim_grid.addWidget(QtWidgets.QLabel("Rộng W đích (mm):"), 0, 0)
            dim_grid.addWidget(self.resize_w_spin, 0, 1)
            dim_grid.addWidget(QtWidgets.QLabel("Số lát giãn X:"), 0, 2)
            dim_grid.addWidget(self.resize_slices_x_spin, 0, 3)

            dim_grid.addWidget(QtWidgets.QLabel("Sâu D đích (mm):"), 1, 0)
            dim_grid.addWidget(self.resize_d_spin, 1, 1)
            dim_grid.addWidget(QtWidgets.QLabel("Lát Y:"), 1, 2)
            dim_grid.addWidget(self.resize_slices_y_spin, 1, 3)

            dim_grid.addWidget(QtWidgets.QLabel("Cao H đích (mm):"), 2, 0)
            dim_grid.addWidget(self.resize_h_spin, 2, 1)
            dim_grid.addWidget(QtWidgets.QLabel("Lát Z:"), 2, 2)
            dim_grid.addWidget(self.resize_slices_z_spin, 2, 3)
            tab2_layout.addWidget(dim_group)

            self.resize_delta_label = QtWidgets.QLabel("Chênh lệch: chưa đọc mẫu gốc")
            tab2_layout.addWidget(self.resize_delta_label)

            opt_group = QtWidgets.QGroupBox("3. Bảo vệ chi tiết && Vật liệu")
            opt_layout = QtWidgets.QVBoxLayout(opt_group)

            self.resize_protect_rigid_cb = QtWidgets.QCheckBox("Khóa cứng tay nắm / hoa văn nhỏ")
            self.resize_protect_rigid_cb.setChecked(True)

            self.resize_auto_uvw_cb = QtWidgets.QCheckBox("Tự gắn Box UVW Map (1000mm)")
            self.resize_auto_uvw_cb.setChecked(True)

            opt_layout.addWidget(self.resize_protect_rigid_cb)
            opt_layout.addWidget(self.resize_auto_uvw_cb)
            tab2_layout.addWidget(opt_group)

            slice_btn_row = QtWidgets.QHBoxLayout()
            self.btn_resize_preview_slices = QtWidgets.QPushButton("Xem trước mặt cắt")
            self.btn_resize_preview_slices.setMinimumHeight(34)
            self.btn_resize_preview_slices.clicked.connect(self._on_resize_preview_slices)

            self.btn_resize_clear_slices = QtWidgets.QPushButton("Ẩn mặt cắt")
            self.btn_resize_clear_slices.setMinimumHeight(34)
            self.btn_resize_clear_slices.clicked.connect(self._on_resize_clear_slices)

            slice_btn_row.addWidget(self.btn_resize_preview_slices)
            slice_btn_row.addWidget(self.btn_resize_clear_slices)
            tab2_layout.addLayout(slice_btn_row)

            self.btn_smart_resize_apply = QtWidgets.QPushButton("Thực hiện co giãn thông minh")
            self.btn_smart_resize_apply.setObjectName("primaryButton")
            self.btn_smart_resize_apply.setMinimumHeight(40)
            self.btn_smart_resize_apply.clicked.connect(self._on_smart_resize_apply)
            tab2_layout.addWidget(self.btn_smart_resize_apply)
            tab2_layout.addStretch(1)

            self.main_tabs.addTab(tab_resize, "Co giãn thông minh (Thư viện)")

        def _base_url(self) -> str:
            return self.server_url_input.text().strip().rstrip("/") or DEFAULT_SERVER_URL

        def _start_worker(
            self,
            method: str,
            url: str,
            payload: Optional[Dict[str, Any]],
            on_ok: Any,
            timeout: float = 30.0,
        ) -> None:
            if ApiWorker is None:
                self._set_status("Lỗi: PySide2/ApiWorker không khả dụng.", is_error=True)
                return
            worker = ApiWorker(method=method, url=url, payload=payload, timeout=timeout, parent=self)
            worker.finished_ok.connect(on_ok)
            worker.failed.connect(self._on_worker_failed)
            worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
            self._active_workers.append(worker)
            self._set_status(f"Đang gọi {method} {url} ...")
            worker.start()

        def _cleanup_worker(self, worker: Any) -> None:
            if worker in self._active_workers:
                self._active_workers.remove(worker)
            worker.deleteLater()

        def _set_status(self, message: str, is_error: bool = False) -> None:
            color = "#f87171" if is_error else "#6ee7b7"
            self.status_label.setStyleSheet(f"color: {color}; font-weight: bold;")
            self.status_label.setText(message)

        def _on_worker_failed(self, err_msg: str) -> None:
            self._set_status(f"Lỗi: {err_msg}", is_error=True)
            QtWidgets.QMessageBox.warning(self, "MỘC — Lỗi kết nối / API", err_msg)

        def _on_check_health(self) -> None:
            url = f"{self._base_url()}/health"
            self._start_worker("GET", url, None, self._handle_health_ok, timeout=10.0)

        def _handle_health_ok(self, data: Dict[str, Any]) -> None:
            profiles = data.get("factory_profiles") or []
            if isinstance(profiles, list) and profiles:
                current = self.factory_profile_combo.currentText()
                self.factory_profile_combo.clear()
                for prof in profiles:
                    self.factory_profile_combo.addItem(str(prof))
                idx = self.factory_profile_combo.findText(current)
                if idx >= 0:
                    self.factory_profile_combo.setCurrentIndex(idx)
            version = data.get("version", "?")
            self._set_status(f"Kết nối OK — MỘC v{version} ({len(profiles)} hồ sơ xưởng).")

        def _read_selected_box_on_main_thread(self) -> Dict[str, Any]:
            rt = _get_max_runtime()
            selection = list(rt.selection)
            if not selection:
                raise ValueError("Hãy chọn 1 khối Box đầu vào trong 3ds Max trước.")
            return read_box_input(rt, selection[0])

        def _on_preset_compile(self) -> None:
            self._editing_root_node = None
            try:
                box_data = self._read_selected_box_on_main_thread()
            except Exception as exc:
                self._on_worker_failed(str(exc))
                return

            payload: Dict[str, Any] = {
                "cabinet_type": "wardrobe",
                "width": box_data["width"],
                "depth": box_data["depth"],
                "height": box_data["height"],
                "base_z": box_data["base_z"],
                "world_transform": box_data["world_transform"],
                "room_name": self.room_name_input.text().strip() or "PN_MASTER",
                "factory_profile": self.factory_profile_combo.currentText().strip() or "xuong_mac_dinh",
                "door_type": str(self.door_type_combo.currentData() or self.door_type_combo.currentText() or "HINGED").strip(),
                "left_wall_filler": float(self.left_filler_spin.value()),
                "right_wall_filler": float(self.right_filler_spin.value()),
            }
            url = f"{self._base_url()}/preset/compile"
            self._start_worker("POST", url, payload, self._handle_compile_response, timeout=30.0)

        def _on_choose_reference_image(self) -> None:
            file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self,
                "Chọn ảnh mẫu cho AI Thiết Kế",
                "",
                "Hình ảnh (*.jpg *.jpeg *.png *.webp)",
            )
            if not file_path:
                return
            try:
                encoded, mime_type = encode_reference_image(file_path)
            except Exception as exc:
                self._on_worker_failed(str(exc))
                return
            self._ref_image_base64 = encoded
            self._ref_image_mime = mime_type
            self.ref_image_label.setText(Path(file_path).name)
            self._set_status(f"Đã đính kèm ảnh mẫu: {Path(file_path).name} ({mime_type}).")

        def _on_clear_reference_image(self) -> None:
            self._ref_image_base64 = None
            self._ref_image_mime = "image/jpeg"
            self.ref_image_label.setText("Chưa đính kèm ảnh mẫu")

        def _on_ai_plan(self) -> None:
            self._editing_root_node = None
            prompt_text = self.prompt_input.text().strip()
            if not prompt_text:
                self._on_worker_failed("Vui lòng nhập mô tả yêu cầu tiếng Việt cho AI.")
                return
            try:
                box_data = self._read_selected_box_on_main_thread()
            except Exception as exc:
                self._on_worker_failed(str(exc))
                return

            payload: Dict[str, Any] = {
                "prompt": prompt_text,
                "box": box_data,
                "cabinet_type": "wardrobe",
                "room_name": self.room_name_input.text().strip() or "PN_MASTER",
                "factory_profile": self.factory_profile_combo.currentText().strip() or "xuong_mac_dinh",
            }
            if self._ref_image_base64:
                payload["image_base64"] = self._ref_image_base64
                payload["image_mime_type"] = self._ref_image_mime
            url = f"{self._base_url()}/ai/plan"
            self._start_worker("POST", url, payload, self._handle_compile_response, timeout=60.0)

        def _on_edit_selected_cabinet(self) -> None:
            try:
                rt = _get_max_runtime()
                selection = list(rt.selection)
                if not selection:
                    raise ValueError("Hãy chọn 1 node MOC_ROOT cần sửa trong 3ds Max.")
                root_node = selection[0]

                appdata = load_node_appdata(rt, root_node)
                if not appdata or not isinstance(appdata.get("spec"), dict):
                    node_name = getattr(root_node, "name", "")
                    raise ValueError(
                        f"Node '{node_name}' là khối Box thô đầu vào, không phải tủ MỘC đã dựng. "
                        "Hãy bấm 'Tạo Preset' hoặc 'AI Thiết Kế' để tạo tủ mới, "
                        "hoặc chọn node 'MOC_ROOT_...' để sửa tủ."
                    )

                final_cid, id_changed = ensure_unique_cabinet_root(rt, root_node)
                appdata = load_node_appdata(rt, root_node) or appdata

                spec = appdata["spec"]
                compiled_saved = appdata.get("compiled") or {}
                expected_parts = compiled_saved.get("parts") or []
                drift = check_sync_drift(rt, root_node, expected_parts)

                self._editing_root_node = root_node
                self._current_spec = spec
                self._populate_fields_from_spec(spec)

                notes: List[str] = []
                if id_changed:
                    notes.append(f"Đã cấp ID mới chống trùng: {final_cid}")
                if not drift.get("ok", True):
                    notes.append(
                        f"Cảnh báo Sync Drift: scale_ok={drift.get('scale_ok')}, "
                        f"lệch {len(drift.get('drifted_parts', []))} phần tử."
                    )
                if notes:
                    QtWidgets.QMessageBox.information(self, "MỘC — Kiểm tra Sửa Tủ", "\n".join(notes))

                url = f"{self._base_url()}/audit/compile"
                self._start_worker("POST", url, spec, self._handle_audit_only_response, timeout=30.0)
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def _on_update_audit(self) -> None:
            if not isinstance(self._current_spec, dict):
                self._on_worker_failed("Chưa có thiết kế hiện tại để cập nhật. Hãy chọn tủ hoặc tạo Preset trước.")
                return
            self._current_spec["room_name"] = self.room_name_input.text().strip() or "PN_MASTER"
            self._current_spec["factory_profile"] = (
                self.factory_profile_combo.currentText().strip() or "xuong_mac_dinh"
            )
            overrides = dict(self._current_spec.get("overrides") or {})
            overrides["door_type"] = str(self.door_type_combo.currentData() or self.door_type_combo.currentText() or "HINGED").strip()
            overrides["left_wall_filler"] = float(self.left_filler_spin.value())
            overrides["right_wall_filler"] = float(self.right_filler_spin.value())
            self._current_spec["overrides"] = overrides

            url = f"{self._base_url()}/audit/compile"
            self._start_worker("POST", url, self._current_spec, self._handle_audit_only_response, timeout=30.0)

        def _populate_fields_from_spec(self, spec: Dict[str, Any]) -> None:
            room = str(spec.get("room_name", "PN_MASTER"))
            self.room_name_input.setText(room)
            prof = str(spec.get("factory_profile", "xuong_mac_dinh"))
            idx = self.factory_profile_combo.findText(prof)
            if idx >= 0:
                self.factory_profile_combo.setCurrentIndex(idx)
            overrides = spec.get("overrides") or {}
            door_type = str(overrides.get("door_type", "HINGED")).upper()
            d_idx = self.door_type_combo.findData(door_type)
            if d_idx < 0:
                d_idx = self.door_type_combo.findText(door_type)
            if d_idx >= 0:
                self.door_type_combo.setCurrentIndex(d_idx)
            self._syncing_table = True
            try:
                self.left_filler_spin.setValue(float(overrides.get("left_wall_filler", 0.0)))
                self.right_filler_spin.setValue(float(overrides.get("right_wall_filler", 0.0)))
                segs = (spec.get("placement") or {}).get("segments") or []
                if isinstance(segs, list) and segs and isinstance(segs[0], dict):
                    self.total_w_spin.setValue(float(segs[0].get("length", 2400.0)))
                    self.total_d_spin.setValue(float(segs[0].get("base_depth", 600.0)))
                th_val = overrides.get("total_height") or spec.get("ceiling_height")
                if th_val is not None:
                    self.total_h_spin.setValue(float(th_val))
            finally:
                self._syncing_table = False

            upper_h = overrides.get("upper_cabinet_height")
            self.upper_cabinet_cb.setChecked(upper_h is None or float(upper_h) > 0.0)
            u_style = str(overrides.get("upper_door_style", "BEVELED_45")).upper()
            u_idx = self.upper_door_style_combo.findData(u_style)
            if u_idx < 0:
                u_idx = self.upper_door_style_combo.findText(u_style)
            if u_idx >= 0:
                self.upper_door_style_combo.setCurrentIndex(u_idx)

            modules = spec.get("modules") or []
            if isinstance(modules, list):
                self._syncing_table = True
                try:
                    for mod in modules:
                        if isinstance(mod, dict) and str(mod.get("role", "")).upper() == "ROUNDED_END_SHELF":
                            mod_ov = mod.get("module_overrides") or {}
                            if "rounded_radius" in mod_ov:
                                self.rounded_radius_spin.setValue(float(mod_ov["rounded_radius"]))
                            if "rounded_style" in mod_ov:
                                rs_idx = self.rounded_style_combo.findData(
                                    str(mod_ov["rounded_style"]).strip().upper()
                                )
                                if rs_idx >= 0:
                                    self.rounded_style_combo.setCurrentIndex(rs_idx)
                            if "rounded_lower_height" in mod_ov:
                                self.rounded_lower_h_spin.setValue(float(mod_ov["rounded_lower_height"]))
                            if "rounded_lower_mode" in mod_ov:
                                rm_idx = self.rounded_lower_mode_combo.findData(
                                    str(mod_ov["rounded_lower_mode"]).strip().upper()
                                )
                                if rm_idx >= 0:
                                    self.rounded_lower_mode_combo.setCurrentIndex(rm_idx)
                            break
                finally:
                    self._syncing_table = False
                self._populate_module_table(modules)

        def _populate_module_table(self, modules: List[Dict[str, Any]]) -> None:
            self._syncing_table = True
            try:
                self.module_table.setRowCount(0)
                for idx, mod in enumerate(modules, start=1):
                    if not isinstance(mod, dict):
                        continue
                    mod_ov = mod.get("module_overrides") or {}
                    role_u = str(mod.get("role", "HANGING_LONG")).upper()
                    locked_val = (
                        bool(mod["locked"])
                        if "locked" in mod
                        else (role_u in ("OPEN_SHELF", "ROUNDED_END_SHELF"))
                    )
                    self._append_module_table_row(
                        mod_id=str(mod.get("id") or f"M{idx}"),
                        width=float(mod.get("width", 800.0)),
                        role=role_u,
                        door_material=str(mod.get("door_material", "WOOD")).upper(),
                        door_count=int(mod.get("door_count", 2) or 0),
                        inner_drawers=int(mod.get("inner_drawers", 0) or 0),
                        outer_drawers=int(
                            mod.get("outer_drawers", mod_ov.get("outer_drawers", 0)) or 0
                        ),
                        locked=locked_val,
                    )
            finally:
                self._syncing_table = False
            self._update_width_sum_label()

        def _append_module_table_row(
            self,
            mod_id: str,
            width: float,
            role: str,
            door_material: str,
            door_count: int,
            inner_drawers: int,
            outer_drawers: int,
            locked: Optional[bool] = None,
        ) -> None:
            row = self.module_table.rowCount()
            self.module_table.insertRow(row)

            id_item = QtWidgets.QTableWidgetItem(mod_id)
            id_item.setFlags(id_item.flags() & ~QtCore.Qt.ItemIsEditable)
            self.module_table.setItem(row, 0, id_item)

            w_spin = QtWidgets.QDoubleSpinBox()
            w_spin.setRange(150.0, 2000.0)
            w_spin.setValue(float(width))
            w_spin.editingFinished.connect(self._on_module_width_edited)
            self.module_table.setCellWidget(row, 1, w_spin)

            role_cb = QtWidgets.QComboBox()
            for code, vi_label in MODULE_ROLE_LABELS:
                role_cb.addItem(vi_label, code)
            r_idx = role_cb.findData(role)
            if r_idx < 0:
                r_idx = role_cb.findText(role)
            if r_idx >= 0:
                role_cb.setCurrentIndex(r_idx)
            self.module_table.setCellWidget(row, 2, role_cb)

            mat_cb = QtWidgets.QComboBox()
            for code, vi_label in DOOR_MATERIAL_LABELS:
                mat_cb.addItem(vi_label, code)
            m_idx = mat_cb.findData(door_material)
            if m_idx < 0:
                m_idx = mat_cb.findText(door_material)
            if m_idx >= 0:
                mat_cb.setCurrentIndex(m_idx)
            self.module_table.setCellWidget(row, 3, mat_cb)

            dc_spin = QtWidgets.QSpinBox()
            dc_spin.setRange(0, 4)
            dc_spin.setValue(int(door_count))
            dc_spin.valueChanged.connect(self._on_module_door_count_changed)
            self.module_table.setCellWidget(row, 4, dc_spin)

            idrw_spin = QtWidgets.QSpinBox()
            idrw_spin.setRange(0, 6)
            idrw_spin.setValue(int(inner_drawers))
            self.module_table.setCellWidget(row, 5, idrw_spin)

            odrw_spin = QtWidgets.QSpinBox()
            odrw_spin.setRange(0, 6)
            odrw_spin.setValue(int(outer_drawers))
            self.module_table.setCellWidget(row, 6, odrw_spin)

            lock_cb = QtWidgets.QCheckBox()
            is_locked = (
                bool(locked)
                if locked is not None
                else (str(role).upper() in ("OPEN_SHELF", "ROUNDED_END_SHELF"))
            )
            lock_cb.setChecked(is_locked)
            self.module_table.setCellWidget(row, 7, lock_cb)

        def _read_module_table_rows(self) -> List[Dict[str, Any]]:
            rows: List[Dict[str, Any]] = []
            for r in range(self.module_table.rowCount()):
                w_widget = self.module_table.cellWidget(r, 1)
                role_widget = self.module_table.cellWidget(r, 2)
                mat_widget = self.module_table.cellWidget(r, 3)
                dc_widget = self.module_table.cellWidget(r, 4)
                idrw_widget = self.module_table.cellWidget(r, 5)
                odrw_widget = self.module_table.cellWidget(r, 6)
                lock_widget = self.module_table.cellWidget(r, 7)
                rows.append(
                    {
                        "id": f"M{r + 1}",
                        "width": float(w_widget.value()) if w_widget is not None else 800.0,
                        "role": str(role_widget.currentData() or role_widget.currentText()) if role_widget is not None else "HANGING_LONG",
                        "door_material": str(mat_widget.currentData() or mat_widget.currentText()) if mat_widget is not None else "WOOD",
                        "door_count": int(dc_widget.value()) if dc_widget is not None else 2,
                        "inner_drawers": int(idrw_widget.value()) if idrw_widget is not None else 0,
                        "outer_drawers": int(odrw_widget.value()) if odrw_widget is not None else 0,
                        "locked": bool(lock_widget.isChecked()) if lock_widget is not None else False,
                    }
                )
            return rows

        def _update_width_sum_label(self) -> None:
            rows = self._read_module_table_rows()
            lf = float(self.left_filler_spin.value())
            rf = float(self.right_filler_spin.value())
            mod_sum = sum(float(r.get("width", 0.0)) for r in rows) + lf + rf
            total_w = float(self.total_w_spin.value())
            self.width_sum_label.setText(
                f"Tổng khoang: {mod_sum:.0f} / W tổng: {total_w:.0f} mm"
            )

        def _on_total_width_changed(self) -> None:
            if self._syncing_table or self._is_rebalancing:
                return
            rows = self._read_module_table_rows()
            if rows:
                self._is_rebalancing = True
                try:
                    balanced = rebalance_module_widths(
                        rows,
                        total_width=float(self.total_w_spin.value()),
                        left_filler=float(self.left_filler_spin.value()),
                        right_filler=float(self.right_filler_spin.value()),
                        edited_index=None,
                        equal_door_width=True,
                    )
                    self._populate_module_table(balanced)
                finally:
                    self._is_rebalancing = False
                self._on_apply_modules_to_2d()
            else:
                self._update_width_sum_label()

        def _on_module_width_edited(self, row_idx: Optional[int] = None) -> None:
            if self._syncing_table or self._is_rebalancing:
                return
            edited_idx: Optional[int] = row_idx if isinstance(row_idx, int) else None
            if edited_idx is None:
                sender = self.sender()
                for r in range(self.module_table.rowCount()):
                    if self.module_table.cellWidget(r, 1) is sender:
                        edited_idx = r
                        break
            rows = self._read_module_table_rows()
            if not rows:
                self._update_width_sum_label()
                return
            self._is_rebalancing = True
            try:
                balanced = rebalance_module_widths(
                    rows,
                    total_width=float(self.total_w_spin.value()),
                    left_filler=float(self.left_filler_spin.value()),
                    right_filler=float(self.right_filler_spin.value()),
                    edited_index=edited_idx,
                    equal_door_width=True,
                )
                self._populate_module_table(balanced)
            finally:
                self._is_rebalancing = False
            self._on_apply_modules_to_2d()

        def _on_module_door_count_changed(self) -> None:
            if self._syncing_table or self._is_rebalancing:
                return
            rows = self._read_module_table_rows()
            if not rows:
                return
            self._is_rebalancing = True
            try:
                balanced = rebalance_module_widths(
                    rows,
                    total_width=float(self.total_w_spin.value()),
                    left_filler=float(self.left_filler_spin.value()),
                    right_filler=float(self.right_filler_spin.value()),
                    edited_index=None,
                    equal_door_width=True,
                )
                self._populate_module_table(balanced)
            finally:
                self._is_rebalancing = False
            self._on_apply_modules_to_2d()

        def _on_rounded_option_changed(self) -> None:
            if self._syncing_table or self._is_rebalancing:
                return
            if self.module_table.rowCount() > 0:
                self._on_apply_modules_to_2d()

        def _read_valid_selected_box_if_any(self) -> Optional[Dict[str, Any]]:
            try:
                rt = _get_max_runtime()
                selection = list(rt.selection)
                if not selection:
                    return None
                node = selection[0]
                node_name = str(getattr(node, "name", "") or "")
                if node_name.startswith("MOC_ROOT_"):
                    return None
                return read_box_input(rt, node)
            except Exception:
                return None

        def _on_read_box_dims(self) -> None:
            try:
                box_data = self._read_selected_box_on_main_thread()
            except Exception as exc:
                self._on_worker_failed(str(exc))
                return
            self._syncing_table = True
            try:
                self.total_w_spin.setValue(float(box_data["width"]))
                self.total_d_spin.setValue(float(box_data["depth"]))
                self.total_h_spin.setValue(float(box_data["height"]))
            finally:
                self._syncing_table = False
            self._ensure_base_spec_for_dynamic_block(prefer_selected_box=True)
            self._on_total_width_changed()
            self._set_status(
                f"Đã đọc Box: W={box_data['width']:.1f} × D={box_data['depth']:.1f} × H={box_data['height']:.1f} mm."
            )

        def _ensure_base_spec_for_dynamic_block(self, prefer_selected_box: bool = True) -> Dict[str, Any]:
            box_data = self._read_valid_selected_box_if_any() if prefer_selected_box else None
            if box_data is not None:
                width = float(box_data.get("width", self.total_w_spin.value()))
                depth = float(box_data.get("depth", self.total_d_spin.value()))
                height = float(box_data.get("height", self.total_h_spin.value()))
                base_z = float(box_data.get("base_z", 0.0))
                wt = dict(
                    box_data.get("world_transform")
                    or {"x": 0.0, "y": 0.0, "z": base_z, "rotation_z": 0.0}
                )
                self._syncing_table = True
                try:
                    self.total_w_spin.setValue(width)
                    self.total_d_spin.setValue(depth)
                    self.total_h_spin.setValue(height)
                finally:
                    self._syncing_table = False

                if isinstance(self._current_spec, dict):
                    placement = dict(self._current_spec.get("placement") or {})
                    placement["base_z"] = base_z
                    placement["world_transform"] = wt
                    placement["wall_polyline"] = [[0.0, 0.0], [width, 0.0]]
                    segs = list(placement.get("segments") or [])
                    if segs and isinstance(segs[0], dict):
                        segs[0] = dict(segs[0])
                        segs[0]["length"] = width
                        segs[0]["base_depth"] = depth
                        segs[0]["upper_depth"] = depth
                    else:
                        segs = [
                            {
                                "id": "SEG_A",
                                "length": width,
                                "base_depth": depth,
                                "upper_depth": depth,
                            }
                        ]
                    placement["segments"] = segs
                    self._current_spec["placement"] = placement
                    ov = dict(self._current_spec.get("overrides") or {})
                    ov["total_height"] = height
                    self._current_spec["overrides"] = ov
                    self._current_spec["ceiling_height"] = max(2700.0, base_z + height)
                    return self._current_spec
            elif isinstance(self._current_spec, dict):
                width = float(self.total_w_spin.value())
                depth = float(self.total_d_spin.value())
                height = float(self.total_h_spin.value())
                placement = dict(self._current_spec.get("placement") or {})
                base_z = float(placement.get("base_z", 0.0))
                segs = list(placement.get("segments") or [])
                if segs and isinstance(segs[0], dict):
                    segs[0] = dict(segs[0])
                    segs[0]["length"] = width
                    segs[0]["base_depth"] = depth
                    segs[0]["upper_depth"] = depth
                    placement["segments"] = segs
                placement["wall_polyline"] = [[0.0, 0.0], [width, 0.0]]
                self._current_spec["placement"] = placement
                ov = dict(self._current_spec.get("overrides") or {})
                ov["total_height"] = height
                self._current_spec["overrides"] = ov
                self._current_spec["ceiling_height"] = max(2700.0, base_z + height)
                return self._current_spec
            else:
                width = float(self.total_w_spin.value())
                depth = float(self.total_d_spin.value())
                height = float(self.total_h_spin.value())
                base_z = 0.0
                wt = {"x": 0.0, "y": 0.0, "z": 0.0, "rotation_z": 0.0}

            room_name = self.room_name_input.text().strip() or "PN_MASTER"
            factory_profile = self.factory_profile_combo.currentText().strip() or "xuong_mac_dinh"
            door_type = str(self.door_type_combo.currentData() or "HINGED").strip()
            lf = float(self.left_filler_spin.value())
            rf = float(self.right_filler_spin.value())
            u_style = str(self.upper_door_style_combo.currentData() or "BEVELED_45").strip()

            base_spec: Dict[str, Any] = {
                "schema_version": "5.5.1",
                "moc_cabinet_id": f"TA01_{room_name}_DYN",
                "cabinet_type": "wardrobe",
                "room_name": room_name,
                "factory_profile": factory_profile,
                "ceiling_height": max(2700.0, base_z + height),
                "placement": {
                    "shape": "I_SHAPE",
                    "base_z": base_z,
                    "world_transform": wt,
                    "wall_polyline": [[0.0, 0.0], [width, 0.0]],
                    "flip_wall_side": False,
                    "segments": [
                        {
                            "id": "SEG_A",
                            "length": width,
                            "base_depth": depth,
                            "upper_depth": depth,
                        }
                    ],
                },
                "overrides": {
                    "door_type": door_type,
                    "total_height": height,
                    "left_wall_filler": lf,
                    "right_wall_filler": rf,
                    "upper_door_style": u_style,
                },
                "modules": [
                    {
                        "id": "M1",
                        "segment_id": "SEG_A",
                        "tier": "FULL",
                        "role": "HANGING_LONG",
                        "width": max(400.0, width - lf - rf),
                        "door_count": 2,
                        "door_material": "WOOD",
                        "inner_drawers": 0,
                        "module_overrides": {"outer_drawers": 0, "door_type": door_type},
                    }
                ],
                "confirmed_warnings": [],
            }
            self._current_spec = base_spec
            return base_spec

        def _on_build_combinatorial(self) -> None:
            self._ensure_base_spec_for_dynamic_block(prefer_selected_box=True)
            rows = build_combinatorial_wardrobe_rows(
                total_width=float(self.total_w_spin.value()),
                left_end=str(self.combo_left_end.currentData() or "NONE"),
                left_end_w=float(self.combo_left_w_spin.value()),
                mid_count=int(self.combo_mid_count.currentData() or 2),
                mid_door_mode=str(self.combo_mid_door_mode.currentData() or "AUTO"),
                glass_bays=int(self.combo_glass_bays.currentData() or 0),
                right_end=str(self.combo_right_end.currentData() or "NONE"),
                right_end_w=float(self.combo_right_w_spin.value()),
                door_type=str(self.door_type_combo.currentData() or "HINGED"),
                left_filler=float(self.left_filler_spin.value()),
                right_filler=float(self.right_filler_spin.value()),
            )
            self._populate_module_table(rows)
            self._on_apply_modules_to_2d()

        def _on_rebalance_middle_bays(self) -> None:
            rows = self._read_module_table_rows()
            if not rows:
                return
            self._is_rebalancing = True
            try:
                balanced = rebalance_module_widths(
                    rows,
                    total_width=float(self.total_w_spin.value()),
                    left_filler=float(self.left_filler_spin.value()),
                    right_filler=float(self.right_filler_spin.value()),
                    edited_index=None,
                    equal_door_width=True,
                )
                self._populate_module_table(balanced)
            finally:
                self._is_rebalancing = False
            self._on_apply_modules_to_2d()

        _on_rebalance_middle_modules = _on_rebalance_middle_bays

        def _on_flip_left_right(self) -> None:
            rows = self._read_module_table_rows()
            if not rows:
                return
            flipped_rows, new_lf, new_rf = flip_wardrobe_left_right(
                rows,
                left_filler=float(self.left_filler_spin.value()),
                right_filler=float(self.right_filler_spin.value()),
            )
            self._syncing_table = True
            try:
                old_left_idx = self.combo_left_end.currentIndex()
                old_right_idx = self.combo_right_end.currentIndex()
                old_left_w = float(self.combo_left_w_spin.value())
                old_right_w = float(self.combo_right_w_spin.value())
                self.combo_left_end.setCurrentIndex(old_right_idx)
                self.combo_right_end.setCurrentIndex(old_left_idx)
                self.combo_left_w_spin.setValue(old_right_w)
                self.combo_right_w_spin.setValue(old_left_w)
                self.left_filler_spin.setValue(new_lf)
                self.right_filler_spin.setValue(new_rf)
            finally:
                self._syncing_table = False
            self._populate_module_table(flipped_rows)
            self._on_apply_modules_to_2d()

        def _on_apply_preset_template(self) -> None:
            tpl_key = str(self.preset_template_combo.currentData() or "STD_3BAY")
            base_spec = self._ensure_base_spec_for_dynamic_block()
            total_w = 2400.0
            depth = 600.0
            height = 2700.0
            segs = (base_spec.get("placement") or {}).get("segments") or []
            if isinstance(segs, list) and segs and isinstance(segs[0], dict):
                total_w = float(segs[0].get("length", total_w))
                depth = float(segs[0].get("base_depth", depth))
            ov = base_spec.get("overrides") or {}
            height = float(ov.get("total_height") or base_spec.get("ceiling_height") or height)

            u_style = str(self.upper_door_style_combo.currentData() or "BEVELED_45").strip()
            tpl = build_preset_template_spec(
                template_key=tpl_key,
                total_width=total_w,
                depth=depth,
                height=height,
                left_filler=float(self.left_filler_spin.value()),
                right_filler=float(self.right_filler_spin.value()),
                has_upper=bool(self.upper_cabinet_cb.isChecked()),
                upper_door_style=u_style,
            )
            dt_idx = self.door_type_combo.findData(tpl["door_type"])
            if dt_idx < 0:
                dt_idx = self.door_type_combo.findText(tpl["door_type"])
            if dt_idx >= 0:
                self.door_type_combo.setCurrentIndex(dt_idx)
            self._populate_module_table(tpl["modules"])
            self._on_apply_modules_to_2d()

        def _on_add_module_row(self) -> None:
            next_idx = self.module_table.rowCount() + 1
            self._append_module_table_row(
                mod_id=f"M{next_idx}",
                width=600.0,
                role="SHELVES",
                door_material="WOOD",
                door_count=2,
                inner_drawers=0,
                outer_drawers=0,
            )

        def _on_remove_module_row(self) -> None:
            row = self.module_table.currentRow()
            if row < 0:
                row = self.module_table.rowCount() - 1
            if row >= 0 and self.module_table.rowCount() > 1:
                self.module_table.removeRow(row)
                for r in range(self.module_table.rowCount()):
                    item = self.module_table.item(r, 0)
                    if item is not None:
                        item.setText(f"M{r + 1}")

        def _on_apply_modules_to_2d(self) -> None:
            base_spec = self._ensure_base_spec_for_dynamic_block()
            rows = self._read_module_table_rows()
            if not rows:
                self._on_worker_failed("Bảng khoang đang trống. Hãy thêm ít nhất 1 khoang.")
                return
            self._current_spec = apply_module_rows_to_spec(
                spec=base_spec,
                rows=rows,
                door_type=str(self.door_type_combo.currentData() or "HINGED").strip(),
                left_filler=float(self.left_filler_spin.value()),
                right_filler=float(self.right_filler_spin.value()),
                has_upper=bool(self.upper_cabinet_cb.isChecked()),
                upper_door_style=str(self.upper_door_style_combo.currentData() or "BEVELED_45").strip(),
                rounded_radius=float(self.rounded_radius_spin.value()),
                rounded_style=str(self.rounded_style_combo.currentData() or "SOLID_FULL").strip(),
                rounded_lower_height=float(self.rounded_lower_h_spin.value()),
                rounded_lower_mode=str(self.rounded_lower_mode_combo.currentData() or "HINGED_BEVELED").strip(),
            )
            self._current_spec["room_name"] = self.room_name_input.text().strip() or "PN_MASTER"
            self._current_spec["factory_profile"] = (
                self.factory_profile_combo.currentText().strip() or "xuong_mac_dinh"
            )
            url = f"{self._base_url()}/audit/compile"
            self._start_worker("POST", url, self._current_spec, self._handle_audit_only_response, timeout=30.0)

        def _handle_compile_response(self, data: Dict[str, Any]) -> None:
            self._current_spec = data.get("spec")
            self._current_compiled = data.get("compiled")
            if isinstance(self._current_spec, dict):
                self._populate_fields_from_spec(self._current_spec)
            self._refresh_preview_and_audit()

        def _handle_audit_only_response(self, compiled_data: Dict[str, Any]) -> None:
            self._current_compiled = compiled_data
            self._refresh_preview_and_audit()

        def _refresh_preview_and_audit(self) -> None:
            if not self._current_compiled:
                return
            self.elevation_front_view.render_compiled(self._current_compiled, view_mode="FRONT")
            self.elevation_section_view.render_compiled(self._current_compiled, view_mode="SECTION")
            self.elevation_plan_view.render_compiled(self._current_compiled, view_mode="PLAN")
            self._render_audit_report(self._current_compiled)
            ok, msg = can_build_compiled(self._current_compiled, self._get_confirmed_codes())
            self._set_status(msg, is_error=not ok)

        def _clear_confirm_checkboxes(self) -> None:
            self._confirm_checkboxes.clear()
            while self.confirm_layout.count():
                item = self.confirm_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

        def _render_audit_report(self, compiled: Dict[str, Any]) -> None:
            self.audit_list.clear()
            self._clear_confirm_checkboxes()

            audit = compiled.get("audit_report") or {}
            items = audit.get("items") or []
            if not items:
                self.audit_list.addItem("[OK] Không có cảnh báo kỹ thuật.")
            else:
                for it in items:
                    level = str(it.get("level", "WARN")).upper()
                    level_vi = _AUDIT_LEVEL_LABELS.get(level, level)
                    code = str(it.get("code", ""))
                    msg = str(it.get("message", ""))
                    self.audit_list.addItem(f"[{level_vi}] {code}: {msg}")

            pending = compiled.get("pending_confirmations") or []
            for code in pending:
                cb = QtWidgets.QCheckBox(f"Xác nhận mục Cam (Cần xác nhận): {code}")
                cb.stateChanged.connect(self._on_confirm_changed)
                self.confirm_layout.addWidget(cb)
                self._confirm_checkboxes[str(code)] = cb

        def _get_confirmed_codes(self) -> List[str]:
            return [code for code, cb in self._confirm_checkboxes.items() if cb.isChecked()]

        def _on_confirm_changed(self) -> None:
            ok, msg = can_build_compiled(self._current_compiled, self._get_confirmed_codes())
            self._set_status(msg, is_error=not ok)

        def _on_build_in_max(self) -> None:
            confirmed = self._get_confirmed_codes()
            ok, msg = can_build_compiled(self._current_compiled, confirmed)
            if not ok:
                self._set_status(msg, is_error=True)
                QtWidgets.QMessageBox.warning(self, "MỘC — Chưa thể dựng", msg)
                return

            try:
                rt = _get_max_runtime()
                spec_to_save = dict(self._current_spec) if isinstance(self._current_spec, dict) else None
                if spec_to_save is not None and confirmed:
                    spec_to_save["confirmed_warnings"] = list(confirmed)
                result = build_compiled_cabinet(
                    rt,
                    self._current_compiled,
                    spec_to_save,
                    replace_root=self._editing_root_node,
                )
                self._editing_root_node = None
                self._set_status(
                    f"Đã dựng xong {result['root_name']} ({result['part_count']} khối)."
                )
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def _on_export_skp_abf(self) -> None:
            if not isinstance(self._current_spec, dict):
                base_spec = self._ensure_base_spec_for_dynamic_block()
                rows = self._read_module_table_rows()
                if not rows:
                    self._on_worker_failed("Bảng khoang đang trống. Hãy tạo mẫu hoặc thêm khoang trước khi xuất.")
                    return
                self._current_spec = apply_module_rows_to_spec(
                    spec=base_spec,
                    rows=rows,
                    door_type=str(self.door_type_combo.currentData() or "HINGED").strip(),
                    left_filler=float(self.left_filler_spin.value()),
                    right_filler=float(self.right_filler_spin.value()),
                    has_upper=bool(self.upper_cabinet_cb.isChecked()),
                    upper_door_style=str(self.upper_door_style_combo.currentData() or "BEVELED_45").strip(),
                    rounded_radius=float(self.rounded_radius_spin.value()),
                    rounded_style=str(self.rounded_style_combo.currentData() or "SOLID_FULL").strip(),
                    rounded_lower_height=float(self.rounded_lower_h_spin.value()),
                    rounded_lower_mode=str(self.rounded_lower_mode_combo.currentData() or "HINGED_BEVELED").strip(),
                )
                self._current_spec["room_name"] = self.room_name_input.text().strip() or "PN_MASTER"
                self._current_spec["factory_profile"] = (
                    self.factory_profile_combo.currentText().strip() or "xuong_mac_dinh"
                )

            payload: Dict[str, Any] = {
                "spec": self._current_spec,
                "back_thickness_mm": 8.0,
            }
            url = f"{self._base_url()}/export/skp"
            self._start_worker(
                "POST",
                url,
                payload,
                self._handle_export_skp_response,
                timeout=120.0,
            )

        def _handle_export_skp_response(self, data: Dict[str, Any]) -> None:
            skp_path = str(data.get("skp_path", ""))
            board_count = int(data.get("board_count", 0))
            back_t = float(data.get("back_thickness_mm", 8.0))
            elapsed = data.get("elapsed_sec", "?")
            self._set_status(
                f"Đã xuất SketchUp ABF ({board_count} tấm, hậu {back_t:.1f}mm, {elapsed}s): {skp_path}"
            )
            QtWidgets.QMessageBox.information(
                self,
                "MỘC — Xuất SketchUp ABF thành công",
                (
                    f"File SketchUp (v2020 chuẩn ABF) đã được xuất:\n{skp_path}\n\n"
                    f"- Số tấm ván ABF: {board_count}\n"
                    f"- Độ dày hậu/đáy NK: {back_t:.1f} mm\n"
                    f"- Thời gian xử lý: {elapsed}s"
                ),
            )

        def _update_resize_delta_label(self) -> None:
            target = (
                float(self.resize_w_spin.value()),
                float(self.resize_d_spin.value()),
                float(self.resize_h_spin.value()),
            )
            self.resize_delta_label.setText(
                format_resize_delta_text(self._resize_origin_size, target)
            )

        def _on_resize_read_source(self) -> None:
            try:
                rt = _get_max_runtime()
                selection = list(rt.selection)
                if not selection:
                    raise ValueError("Hãy chọn cụm đối tượng mẫu cần co giãn trong 3ds Max trước.")
                bbox = measure_nodes_bbox(selection)
                self._resize_source_nodes = selection
                w0 = float(bbox["width"])
                d0 = float(bbox["depth"])
                h0 = float(bbox["height"])
                self._resize_origin_size = (w0, d0, h0)
                self.resize_w_spin.setValue(w0)
                self.resize_d_spin.setValue(d0)
                self.resize_h_spin.setValue(h0)
                self._update_resize_delta_label()
                self.resize_origin_label.setText(
                    f"Mẫu gốc ({len(selection)} node): W={w0:.1f} × D={d0:.1f} × H={h0:.1f} mm"
                )
                self._set_status(
                    f"Đã đọc mẫu gốc ({len(selection)} node): {w0:.1f} × {d0:.1f} × {h0:.1f} mm."
                )
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def _on_resize_read_target_box(self) -> None:
            try:
                box_data = self._read_selected_box_on_main_thread()
                w_dst = float(box_data["width"])
                d_dst = float(box_data["depth"])
                h_dst = float(box_data["height"])
                self.resize_w_spin.setValue(w_dst)
                self.resize_d_spin.setValue(d_dst)
                self.resize_h_spin.setValue(h_dst)
                self._update_resize_delta_label()
                self._set_status(
                    f"Đã lấy kích thước đích từ Box: W={w_dst:.1f} × D={d_dst:.1f} × H={h_dst:.1f} mm."
                )
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def _on_resize_preview_slices(self) -> None:
            try:
                rt = _get_max_runtime()
                nodes = list(self._resize_source_nodes) if self._resize_source_nodes else list(rt.selection)
                if not nodes:
                    raise ValueError(
                        "Chưa có mẫu gốc. Hãy chọn cụm đối tượng và bấm 'Đọc mẫu đang chọn' trước."
                    )
                created = create_slice_preview_planes(
                    rt=rt,
                    nodes=nodes,
                    slices_x=int(self.resize_slices_x_spin.value()),
                    slices_y=int(self.resize_slices_y_spin.value()),
                    slices_z=int(self.resize_slices_z_spin.value()),
                )
                self._set_status(
                    f"Đã dựng {len(created)} mặt cắt xem trước trên Viewport 3ds Max."
                )
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def _on_resize_clear_slices(self) -> None:
            try:
                rt = _get_max_runtime()
                deleted = clear_slice_preview_planes(rt)
                self._set_status(f"Đã ẩn {deleted} mặt cắt xem trước.")
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def _on_smart_resize_apply(self) -> None:
            try:
                rt = _get_max_runtime()
                nodes = list(self._resize_source_nodes) if self._resize_source_nodes else list(rt.selection)
                if not nodes:
                    raise ValueError(
                        "Chưa có mẫu gốc. Hãy chọn cụm đối tượng và bấm 'Đọc mẫu đang chọn' trước."
                    )
                result = smart_resize_nodes(
                    rt=rt,
                    nodes=nodes,
                    target_w=float(self.resize_w_spin.value()),
                    target_d=float(self.resize_d_spin.value()),
                    target_h=float(self.resize_h_spin.value()),
                    slices_x=int(self.resize_slices_x_spin.value()),
                    slices_y=int(self.resize_slices_y_spin.value()),
                    slices_z=int(self.resize_slices_z_spin.value()),
                    protect_rigid=bool(self.resize_protect_rigid_cb.isChecked()),
                    auto_uvw=bool(self.resize_auto_uvw_cb.isChecked()),
                    uvw_tile_mm=1000.0,
                )
                if result.get("skipped_no_change"):
                    self._set_status(
                        "Kích thước đích chưa thay đổi (Δ = 0). Hãy sửa W/D/H đích hoặc bấm 'Lấy W×D×H từ Box đích' trước.",
                        is_error=True,
                    )
                    return
                nw, nd, nh = result["new_size"]
                self._resize_origin_size = (float(nw), float(nd), float(nh))
                self._update_resize_delta_label()
                self.resize_origin_label.setText(
                    f"Mẫu hiện tại ({len(nodes)} node): W={nw:.1f} × D={nd:.1f} × H={nh:.1f} mm"
                )
                self._set_status(
                    f"Smart Resize xong: {result['meshes_processed']} mesh, "
                    f"{result['vertices_moved']} vertex đã dời, "
                    f"{result['rigid_nodes_moved']} phụ kiện khóa cứng → "
                    f"W={nw:.1f} × D={nd:.1f} × H={nh:.1f} mm."
                )
            except Exception as exc:
                self._on_worker_failed(str(exc))

        def closeEvent(self, event: Any) -> None:
            for worker in list(self._active_workers):
                try:
                    worker.cancel()
                    worker.wait(1000)
                except Exception:
                    pass
            self._active_workers.clear()
            super().closeEvent(event)

else:
    MocBuilderPanel = None  # type: ignore


def show_moc_panel(server_url: str = DEFAULT_SERVER_URL) -> Any:
    """Mở hoặc đưa lên trước cửa sổ Panel MỘC dạng Singleton gắn GetQMaxMainWindow()."""
    global _PANEL_INSTANCE

    if QtWidgets is None or MocBuilderPanel is None:
        raise RuntimeError("PySide2 không khả dụng trong môi trường Python hiện tại.")

    if _is_qt_widget_alive(_PANEL_INSTANCE):
        _PANEL_INSTANCE.show()
        _PANEL_INSTANCE.raise_()
        _PANEL_INSTANCE.activateWindow()
        return _PANEL_INSTANCE

    parent = qtmax.GetQMaxMainWindow() if qtmax is not None else None
    _PANEL_INSTANCE = MocBuilderPanel(server_url=server_url, parent=parent)
    _PANEL_INSTANCE.show()
    return _PANEL_INSTANCE
