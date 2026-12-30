"""Trình dịch Câu lệnh Tiếng Việt sang Cấu hình Catalog MỘC v6 (Giai đoạn 4).

- `parse_vietnamese_command_rule_based(prompt)`: Chạy 100% offline, 0 tốn token, chuẩn hóa
  tiếng Việt có dấu & không dấu, trích chính xác `cabinet_type`, `shape`, kích thước
  (`width`, `segment2_width`, `height`, `depth`), `brand`, `features`, `tv_code`,
  `include_soundbar`, `basin_code`, `include_mirror`.
- `parse_vietnamese_command(prompt, use_ai=False, base_dir=None)`: Chạy rule-based làm nền
  tin cậy; chỉ gọi Gemini API bổ trợ khi `use_ai=True` và có `GEMINI_API_KEY`, mọi lỗi đều
  fallback an toàn về rule-based.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

# Tập kích thước TV hợp lệ trong living_and_bath.json
SUPPORTED_TV_SIZES = (43, 50, 55, 65, 75, 85)

# Mapping mặc định độ sâu theo hệ tủ
DEFAULT_DEPTHS: Dict[str, float] = {
    "kitchen": 600.0,
    "wardrobe": 600.0,
    "tv_unit": 380.0,
    "vanity": 500.0,
}

DEFAULT_WIDTHS: Dict[str, float] = {
    "kitchen": 3200.0,
    "wardrobe": 2400.0,
    "tv_unit": 2800.0,
    "vanity": 1200.0,
}

# Pattern 1 token kích thước Việt Nam: 3m2, 3.2m, 3,2m, 3m, 3200mm, 320cm, hoặc số 3-5 chữ số
_DIM_UNIT_PATTERN = r"(?:\d+\s*m\s*\d{1,3}|\d+(?:[.,]\d+)?\s*m|\d+(?:[.,]\d+)?\s*mm|\d+(?:[.,]\d+)?\s*cm|\d{3,5})"


def _normalize_vi(text: str) -> str:
    """Chuyển tiếng Việt có dấu -> chữ thường không dấu, giữ số và dấu phân tách."""
    s = str(text or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.lower().strip()


def _parse_single_dim_mm(token: str) -> Optional[float]:
    """Chuyển 1 chuỗi kích thước Việt Nam sang mm (VD: '3m2' -> 3200.0, '2.1m' -> 2100.0)."""
    t = token.strip().lower()
    if not t:
        return None

    # 3m2 / 3m25 -> 3200 / 3250
    m = re.fullmatch(r"(\d+)\s*m\s*(\d{1,3})", t)
    if m:
        meters = int(m.group(1))
        frac = m.group(2).ljust(3, "0")[:3]
        return round(float(meters * 1000 + int(frac)), 1)

    # 3.2m / 3,2m / 3m
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*m", t)
    if m:
        return round(float(m.group(1).replace(",", ".")) * 1000.0, 1)

    # 3200mm
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*mm", t)
    if m:
        return round(float(m.group(1).replace(",", ".")), 1)

    # 320cm
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*cm", t)
    if m:
        return round(float(m.group(1).replace(",", ".")) * 10.0, 1)

    # Số trần 3-5 chữ số (VD 3200, 600, 2700)
    m = re.fullmatch(r"(\d{3,5})", t)
    if m:
        return round(float(m.group(1)), 1)

    return None


def _detect_cabinet_type(norm: str) -> str:
    if any(kw in norm for kw in ("lavabo", "tu chau", "vanity", "nha tam", "phong tam")):
        return "vanity"
    if any(kw in norm for kw in ("ke tv", "vach tv", "ke tivi", "vach tivi", "tivi", "smart tv")) or re.search(
        r"\btv\b", norm
    ):
        return "tv_unit"
    if any(kw in norm for kw in ("tu ao", "tu quan ao", "wardrobe")):
        return "wardrobe"
    if any(kw in norm for kw in ("bep", "tu bep", "kitchen")):
        return "kitchen"
    return "kitchen"


def _detect_brand(norm: str) -> str:
    brand_map: Tuple[Tuple[str, str], ...] = (
        ("eurogold", "Eurogold"),
        ("garis", "Garis"),
        ("hafele", "Hafele"),
        ("cariny", "Cariny"),
        ("bosseu", "BossEU"),
        ("boss eu", "BossEU"),
        ("blum", "Blum"),
    )
    for kw, canonical in brand_map:
        if kw in norm:
            return canonical
    return "Eurogold"


def _detect_tv_code(norm: str) -> Optional[str]:
    m = re.search(r"\b(43|50|55|65|75|85)\s*(?:\"|''|inch|in\b)", norm)
    if not m:
        m = re.search(r"\b(?:tv|tivi)\s*(43|50|55|65|75|85)\b", norm)
    if m:
        size = int(m.group(1))
        if size in SUPPORTED_TV_SIZES:
            return f"TV-{size}"
    return None


def _detect_basin_code(norm: str) -> str:
    if "kohler" in norm or "ban am" in norm:
        return "KOHLER-K2214X"
    if "inax" in norm or "duong ban" in norm:
        return "INAX-AL293V"
    if "toto" in norm or "am ban" in norm:
        return "TOTO-LT548"
    return "TOTO-LT548"


def _detect_features(norm: str, cabinet_type: str, shape: str) -> List[str]:
    feats: List[str] = []

    def _add(code: str) -> None:
        if code not in feats:
            feats.append(code)

    if cabinet_type == "kitchen":
        if any(kw in norm for kw in ("chau", "bon rua", "sink")):
            _add("SINK")
        if any(kw in norm for kw in ("bep tu", "bep dien", "bep nau", "cooktop")):
            _add("COOKTOP")
        if any(kw in norm for kw in ("may rua bat", "mrb", "rua chen", "dishwasher")):
            _add("DISHWASHER")
        if any(kw in norm for kw in ("dao thot", "gia dao")):
            _add("KNIFE_BOARD")
        if any(kw in norm for kw in ("gia vi", "ke gia vi")):
            _add("PULLOUT_SPICE")
        if any(kw in norm for kw in ("thung gao", "gao")):
            _add("RICE_BIN")
        if any(kw in norm for kw in ("thung rac", "rac")):
            _add("TRASH_BIN")
        if any(kw in norm for kw in ("tu lanh", "fridge")):
            _add("FRIDGE")
        if any(kw in norm for kw in ("tu do kho", "do kho", "tu kho", "pantry")):
            _add("TALL_PANTRY")
        if any(kw in norm for kw in ("thap lo", "tu lo dung", "tu lo nuong dung")):
            _add("OVEN_TOWER")
        elif any(kw in norm for kw in ("lo nuong", "lo vi song", "oven")):
            _add("OVEN_BASE")
        if any(kw in norm for kw in ("mam xoay", "gia goc", "goc lien hoan", "lazy susan")):
            _add("CORNER_LAZY_SUSAN")

        # Đảm bảo tủ bếp luôn có lõi SINK + COOKTOP (và CORNER_LAZY_SUSAN cho chữ L nếu chưa có)
        if not feats:
            feats = ["SINK", "COOKTOP", "KNIFE_BOARD", "PULLOUT_SPICE"]
        else:
            if "SINK" not in feats:
                feats.insert(0, "SINK")
            if "COOKTOP" not in feats:
                feats.insert(1, "COOKTOP")
        if shape == "L_SHAPE" and "CORNER_LAZY_SUSAN" not in feats:
            _add("CORNER_LAZY_SUSAN")

    elif cabinet_type == "wardrobe":
        if any(kw in norm for kw in ("quan au", "gia treo quan", "trouser")):
            _add("TROUSER_RACK")
        if any(kw in norm for kw in ("suot nang ha", "tay nang ha", "nang ha")):
            _add("PULLDOWN_ROD")

    return feats


def parse_vietnamese_command_rule_based(prompt: str) -> Dict[str, Any]:
    """Dịch câu lệnh tiếng Việt sang cấu hình Catalog v6 hoàn toàn offline (0 token)."""
    if not prompt or not str(prompt).strip():
        raise ValueError("Câu lệnh mô tả không được để trống.")

    norm = _normalize_vi(prompt)
    cabinet_type = _detect_cabinet_type(norm)
    brand = _detect_brand(norm)

    # Tách kích thước chiều cao & chiều sâu trước để không nhầm với chiều rộng
    height: float = 2700.0
    depth: float = DEFAULT_DEPTHS.get(cabinet_type, 600.0)
    work_text = norm

    # Loại bỏ cụm TV size (VD "tv 65 inch", '65"') khỏi vùng quét chiều rộng
    work_text = re.sub(r"\b(?:tv|tivi)?\s*(?:43|50|55|65|75|85)\s*(?:\"|''|inch|in\b)", " ", work_text)
    work_text = re.sub(r"\b(?:tv|tivi)\s*(?:43|50|55|65|75|85)\b", " ", work_text)

    m_height = re.search(rf"\b(?:cao|chieu cao|h)\s*[:=]?\s*({_DIM_UNIT_PATTERN})\b", work_text)
    if m_height:
        h_val = _parse_single_dim_mm(m_height.group(1))
        if h_val and 500.0 <= h_val <= 4500.0:
            height = h_val
        work_text = work_text[: m_height.start()] + " " + work_text[m_height.end() :]

    m_depth = re.search(rf"\b(?:sau|chieu sau|d)\s*[:=]?\s*({_DIM_UNIT_PATTERN})\b", work_text)
    if m_depth:
        d_val = _parse_single_dim_mm(m_depth.group(1))
        if d_val and 250.0 <= d_val <= 1200.0:
            depth = d_val
        work_text = work_text[: m_depth.start()] + " " + work_text[m_depth.end() :]

    # Dò cặp kích thước chữ L dạng `3m2 x 2m1` hoặc `3200 x 2100`
    width: Optional[float] = None
    segment2_width: Optional[float] = None
    has_l_keyword = bool(re.search(r"\b(?:chu\s*l|bep\s*l|dang\s*l|hinh\s*l)\b", norm))

    m_pair = re.search(
        rf"\b({_DIM_UNIT_PATTERN})\s*(?:x|×|\*)\s*({_DIM_UNIT_PATTERN})\b",
        work_text,
    )
    if m_pair:
        w1 = _parse_single_dim_mm(m_pair.group(1))
        w2 = _parse_single_dim_mm(m_pair.group(2))
        if w1 and w2 and w1 >= 600.0 and w2 >= 600.0:
            width = w1
            segment2_width = w2

    shape = "L_SHAPE" if (cabinet_type == "kitchen" and (has_l_keyword or segment2_width is not None)) else "I_SHAPE"

    # Nếu chưa có width từ cặp chữ L, tìm kích thước rộng đơn lẻ
    if width is None:
        m_w_explicit = re.search(
            rf"\b(?:rong|dai|chieu dai|chieu rong|w)\s*[:=]?\s*({_DIM_UNIT_PATTERN})\b",
            work_text,
        )
        if m_w_explicit:
            w_val = _parse_single_dim_mm(m_w_explicit.group(1))
            if w_val and 600.0 <= w_val <= 12000.0:
                width = w_val

    if width is None:
        # Quét các token kích thước có đơn vị rõ ràng trước (3m2, 2.4m, 3200mm)
        for m in re.finditer(
            r"\b(\d+\s*m\s*\d{1,3}|\d+(?:[.,]\d+)?\s*m|\d+(?:[.,]\d+)?\s*mm|\d+(?:[.,]\d+)?\s*cm)\b",
            work_text,
        ):
            w_val = _parse_single_dim_mm(m.group(1))
            if w_val and 600.0 <= w_val <= 12000.0:
                width = w_val
                break

    if width is None:
        # Fallback: số trần 4 chữ số (VD 3200, 2400, 1200)
        for m in re.finditer(r"\b(\d{4})\b", work_text):
            w_val = float(m.group(1))
            if 600.0 <= w_val <= 12000.0:
                width = w_val
                break

    if width is None:
        width = DEFAULT_WIDTHS.get(cabinet_type, 3200.0)

    if shape == "L_SHAPE" and segment2_width is None:
        segment2_width = round(max(1800.0, width * 0.7), 1)
    elif shape != "L_SHAPE":
        segment2_width = None

    features = _detect_features(norm, cabinet_type=cabinet_type, shape=shape)

    tv_code: Optional[str] = None
    include_soundbar = False
    if cabinet_type == "tv_unit":
        tv_code = _detect_tv_code(norm) or "TV-65"
        include_soundbar = any(kw in norm for kw in ("soundbar", "loa"))

    basin_code: Optional[str] = None
    include_mirror = True
    if cabinet_type == "vanity":
        basin_code = _detect_basin_code(norm)
        if any(kw in norm for kw in ("khong guong", "bo guong", "khong can guong")):
            include_mirror = False

    return {
        "cabinet_type": cabinet_type,
        "shape": shape,
        "width": round(float(width), 1),
        "segment2_width": round(float(segment2_width), 1) if segment2_width is not None else None,
        "height": round(float(height), 1),
        "depth": round(float(depth), 1),
        "brand": brand,
        "features": features,
        "tv_code": tv_code,
        "include_soundbar": include_soundbar,
        "basin_code": basin_code,
        "include_mirror": include_mirror,
        "source": "rule_based",
        "raw_prompt": prompt.strip(),
    }


def _call_gemini_assist(
    prompt: str,
    baseline: Dict[str, Any],
    base_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Gọi Gemini REST API bổ trợ phân tích câu phức tạp; trả None nếu thiếu key hoặc lỗi."""
    env_path = (Path(base_dir) / ".env") if base_dir is not None else (Path(__file__).resolve().parent.parent / ".env")
    if env_path.exists():
        load_dotenv(env_path, override=False)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    model = os.getenv("GEMINI_PLANNER_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    url = f"{GEMINI_API_BASE}/{model}:generateContent?key={api_key}"

    sys_prompt = (
        "Bạn là bộ trích xuất cấu hình nội thất MỘC v6. "
        "Từ câu mô tả tiếng Việt, chỉ trả về 1 JSON object hợp lệ với các khóa: "
        "cabinet_type ('kitchen'|'wardrobe'|'tv_unit'|'vanity'), shape ('I_SHAPE'|'L_SHAPE'), "
        "width (mm), segment2_width (mm hoặc null), height (mm), depth (mm), "
        "brand ('Eurogold'|'Garis'|'Hafele'|'Cariny'|'BossEU'|'Blum'), "
        "features (list chuỗi), tv_code (string|null), include_soundbar (bool), "
        "basin_code (string|null), include_mirror (bool).\n"
        f"Kết quả phân tích nền hiện tại: {json.dumps(baseline, ensure_ascii=False)}\n"
        f"Câu lệnh người dùng: {prompt}"
    )

    payload = {
        "contents": [{"parts": [{"text": sys_prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.1,
        },
    }

    try:
        resp = httpx.post(url, json=payload, timeout=15.0)
        resp.raise_for_status()
        body = resp.json()
        text = str(body["candidates"][0]["content"]["parts"][0]["text"]).strip()
        fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
        if fence:
            text = fence.group(1).strip()
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def parse_vietnamese_command(
    prompt: str,
    use_ai: bool = False,
    base_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Dịch câu lệnh tiếng Việt sang cấu hình Catalog v6 (rule-based nền + tùy chọn Gemini bổ trợ)."""
    _ = base_dir
    result = parse_vietnamese_command_rule_based(prompt)
    if not use_ai:
        return result

    ai_data = _call_gemini_assist(prompt, result, base_dir=base_dir)
    if not ai_data:
        return result

    merged = dict(result)
    if ai_data.get("cabinet_type") in {"kitchen", "wardrobe", "tv_unit", "vanity"}:
        merged["cabinet_type"] = ai_data["cabinet_type"]
    if ai_data.get("shape") in {"I_SHAPE", "L_SHAPE"}:
        merged["shape"] = ai_data["shape"]
    for num_key in ("width", "segment2_width", "height", "depth"):
        val = ai_data.get(num_key)
        if isinstance(val, (int, float)) and val > 0:
            merged[num_key] = round(float(val), 1)
    if isinstance(ai_data.get("brand"), str) and ai_data["brand"].strip():
        merged["brand"] = ai_data["brand"].strip()
    if isinstance(ai_data.get("features"), list) and ai_data["features"]:
        merged["features"] = [str(f).strip().upper() for f in ai_data["features"] if str(f).strip()]
    if isinstance(ai_data.get("tv_code"), str) and ai_data["tv_code"].strip():
        merged["tv_code"] = ai_data["tv_code"].strip().upper()
    if isinstance(ai_data.get("include_soundbar"), bool):
        merged["include_soundbar"] = ai_data["include_soundbar"]
    if isinstance(ai_data.get("basin_code"), str) and ai_data["basin_code"].strip():
        merged["basin_code"] = ai_data["basin_code"].strip().upper()
    if isinstance(ai_data.get("include_mirror"), bool):
        merged["include_mirror"] = ai_data["include_mirror"]

    merged["source"] = "ai_assisted"
    return merged
