"""Tiện ích chuẩn hóa tiếng Việt (v5.5.1) dùng chung cho BOM / DXF / Layer."""

from __future__ import annotations

import unicodedata
from typing import Dict

display_label_map: Dict[str, str] = {
    "FRIDGE": "Tủ lạnh",
    "SINK": "Chậu rửa",
    "DISHWASHER": "Máy rửa bát",
    "PULLOUT_SPICE": "Giá gia vị",
    "DISH_RACK": "Giá bát nâng hạ",
    "COOKTOP": "Bếp từ",
    "HOOD": "Hút mùi",
    "DRAWER_BANK": "Ngăn kéo",
    "STANDARD": "Khoang tiêu chuẩn",
    "HANGING_LONG": "Treo đồ dài",
    "HANGING_SHORT": "Treo đồ ngắn",
    "SHELVES": "Đợt gấp",
}


def normalize_vi(text: str) -> str:
    """Chuẩn hóa tiếng Việt sang ASCII không dấu, giữ nguyên chữ d/D từ đ/Đ."""
    if not text:
        return ""
    # Bắt buộc thay đ/Đ trước unicodedata.normalize("NFD", ...)
    replaced = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
