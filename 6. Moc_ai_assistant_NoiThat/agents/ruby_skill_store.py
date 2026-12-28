"""Kho Thư viện Hàm Ruby có tham số (`library/ruby_skills/`) cho MỘC v6.5 — GĐ C.

Chức năng:
- Lưu trữ mỗi Skill thành 1 thư mục độc lập `library/ruby_skills/<skill_id>/`:
  * `skill.json`  : Metadata, keywords, danh sách tham số (type/default/unit/description).
  * `script.rb`   : Mã Ruby sạch (bắt buộc qua `validate_ruby_code_safety`) đọc biến `params`.
  * `preview.png` : Ảnh thumbnail chụp từ viewport SketchUp (tùy chọn).
- Tự động kết xuất (`render_skill_ruby`) bằng cách chèn block `params = JSON.parse(...)` an toàn.
- So khớp câu lệnh tiếng Việt (`match_skill`) kèm tự trích xuất kích thước cơ bản (rộng/cao/sâu/bán kính)
  từ prompt & `selection_context` để dựng lại trong `< 1s`, `0` tốn token!
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from agents.bridge_hub import validate_ruby_code_safety

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SKILLS_DIR = BASE_DIR / "library" / "ruby_skills"

SkillCategory = Literal[
    "curved_walls",
    "moldings_ceiling",
    "walls_openings",
    "staircase",
    "decor",
]
SkillParamType = Literal["float", "int", "string", "bool", "json"]
SkillSource = Literal["builtin", "user_saved", "antigravity"]

_DIM_TOKEN_RE = r"(\d+\s*m\s*\d{1,3}|\d+(?:[.,]\d+)?\s*m\b|\d+(?:[.,]\d+)?\s*mm\b|\d+(?:[.,]\d+)?\s*cm\b|\d{3,5}\b)"


class SkillParameter(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    type: SkillParamType = "float"
    default: Any = None
    unit: str = ""
    description: str = ""


class SkillMetadata(BaseModel):
    skill_id: str = Field(..., min_length=2, max_length=64)
    name_vi: str = Field(..., min_length=2, max_length=160)
    category: SkillCategory = "decor"
    description: str = ""
    keywords: List[str] = Field(default_factory=list)
    parameters: List[SkillParameter] = Field(default_factory=list)
    source: SkillSource = "user_saved"
    created_at: str = ""
    updated_at: str = ""


class SaveSkillRequest(BaseModel):
    skill_id: Optional[str] = None
    name_vi: str = Field(..., min_length=2, max_length=160)
    category: SkillCategory = "decor"
    description: str = ""
    keywords: List[str] = Field(default_factory=list)
    parameters: List[SkillParameter] = Field(default_factory=list)
    ruby_code: str = Field(..., min_length=4)
    preview_base64: Optional[str] = None
    source: SkillSource = "user_saved"
    auto_extract_params: bool = True


_AUTO_PARAM_SPECS: Dict[str, Tuple[SkillParamType, str, str]] = {
    "width_mm": ("float", "mm", "Chiều rộng (mm)"),
    "height_mm": ("float", "mm", "Chiều cao (mm)"),
    "depth_mm": ("float", "mm", "Chiều sâu (mm)"),
    "length_mm": ("float", "mm", "Chiều dài (mm)"),
    "thickness_mm": ("float", "mm", "Độ dày (mm)"),
    "radius_mm": ("float", "mm", "Bán kính bo cong (mm)"),
    "radii_mm": ("float", "mm", "Bán kính bo góc (mm)"),
    "drop_mm": ("float", "mm", "Độ giật cấp (mm)"),
    "border_width_mm": ("float", "mm", "Bản rộng viền (mm)"),
    "ceiling_z_mm": ("float", "mm", "Cao độ trần (mm)"),
    "total_height_mm": ("float", "mm", "Tổng chiều cao (mm)"),
    "room_w_mm": ("float", "mm", "Rộng phòng (mm)"),
    "room_d_mm": ("float", "mm", "Sâu phòng (mm)"),
    "tread_mm": ("float", "mm", "Mặt bậc (mm)"),
    "slat_width_mm": ("float", "mm", "Bản rộng lam (mm)"),
    "slat_depth_mm": ("float", "mm", "Chiều sâu lam (mm)"),
    "slat_gap_mm": ("float", "mm", "Khoảng hở lam (mm)"),
    "step_count": ("int", "bậc", "Số bậc"),
    "slat_count": ("int", "thanh", "Số thanh lam"),
}


def auto_parameterize_ruby(ruby_code: str) -> Tuple[str, List[SkillParameter]]:
    """Tự động tách tham số số phổ biến (keyword args `key: 2700.0`) thành `params["key"]`."""
    if not ruby_code or 'params[' in ruby_code or "params['" in ruby_code:
        return ruby_code, []

    found_params: List[SkillParameter] = []
    seen_names: set[str] = set()
    transformed = ruby_code

    for param_name, (ptype, unit, desc) in _AUTO_PARAM_SPECS.items():
        if param_name in seen_names:
            continue
        # Chỉ thay thế dạng keyword argument an toàn: `height_mm: 2700.0` (không nằm trong chuỗi)
        pattern = re.compile(rf"(\b{re.escape(param_name)}\s*:\s*)(-?\d+(?:\.\d+)?)\b")
        m = pattern.search(transformed)
        if not m:
            continue
        raw_num = m.group(2)
        default_val: Any = int(round(float(raw_num))) if ptype == "int" else float(raw_num)
        cast = "to_i" if ptype == "int" else "to_f"
        replacement = f'{m.group(1)}(params["{param_name}"] || {default_val}).{cast}'
        transformed = transformed[: m.start()] + replacement + transformed[m.end() :]
        found_params.append(
            SkillParameter(
                name=param_name,
                type=ptype,
                default=default_val,
                unit=unit,
                description=desc,
            )
        )
        seen_names.add(param_name)

    return transformed, found_params


def get_skill_preview_path(skill_id: str, skills_dir: Optional[Path] = None) -> Optional[Path]:
    safe_id = slugify_skill_id(skill_id)
    preview_file = _skills_root(skills_dir) / safe_id / "preview.png"
    return preview_file if preview_file.exists() else None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_vi_text(text: str) -> str:
    s = str(text or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s.lower()).strip()


def slugify_skill_id(raw: str) -> str:
    norm = normalize_vi_text(raw)
    slug = re.sub(r"[^a-z0-9]+", "_", norm).strip("_")
    slug = slug[:64].strip("_")
    if len(slug) < 2:
        raise ValueError("skill_id hop le phai co it nhat 2 ky tu chu/so.")
    return slug


def _parse_dim_mm(token: str) -> Optional[float]:
    t = token.strip().lower()
    if not t:
        return None
    m = re.fullmatch(r"(\d+)\s*m\s*(\d{1,3})", t)
    if m:
        meters = int(m.group(1))
        frac = m.group(2).ljust(3, "0")[:3]
        return round(float(meters * 1000 + int(frac)), 1)
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*m", t)
    if m:
        return round(float(m.group(1).replace(",", ".")) * 1000.0, 1)
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*mm", t)
    if m:
        return round(float(m.group(1).replace(",", ".")), 1)
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*cm", t)
    if m:
        return round(float(m.group(1).replace(",", ".")) * 10.0, 1)
    m = re.fullmatch(r"(\d{3,5})", t)
    if m:
        return round(float(m.group(1)), 1)
    return None


def _coerce_param_value(param: SkillParameter, raw_val: Any) -> Any:
    if raw_val is None:
        return param.default
    if param.type == "float":
        return float(raw_val)
    if param.type == "int":
        return int(round(float(raw_val)))
    if param.type == "bool":
        if isinstance(raw_val, bool):
            return raw_val
        return str(raw_val).strip().lower() in ("1", "true", "yes", "co", "bat", "on")
    if param.type == "string":
        return str(raw_val)
    # json
    if isinstance(raw_val, str):
        return json.loads(raw_val)
    return raw_val


def _skills_root(skills_dir: Optional[Path] = None) -> Path:
    root = Path(skills_dir) if skills_dir is not None else DEFAULT_SKILLS_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def list_skills(
    category: Optional[str] = None,
    skills_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    root = _skills_root(skills_dir)
    items: List[Dict[str, Any]] = []
    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        meta_file = entry / "skill.json"
        script_file = entry / "script.rb"
        if not meta_file.exists() or not script_file.exists():
            continue
        try:
            meta = SkillMetadata.model_validate_json(meta_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        if category and meta.category != category:
            continue
        data = meta.model_dump(mode="json")
        data["has_preview"] = (entry / "preview.png").exists()
        data["script_lines"] = len(script_file.read_text(encoding="utf-8").splitlines())
        items.append(data)
    return items


def get_skill(
    skill_id: str,
    include_preview: bool = True,
    skills_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    safe_id = slugify_skill_id(skill_id)
    folder = _skills_root(skills_dir) / safe_id
    meta_file = folder / "skill.json"
    script_file = folder / "script.rb"
    if not meta_file.exists() or not script_file.exists():
        return None

    meta = SkillMetadata.model_validate_json(meta_file.read_text(encoding="utf-8"))
    data = meta.model_dump(mode="json")
    data["ruby_code"] = script_file.read_text(encoding="utf-8")
    preview_file = folder / "preview.png"
    data["has_preview"] = preview_file.exists()
    if include_preview and preview_file.exists():
        data["preview_base64"] = base64.b64encode(preview_file.read_bytes()).decode("ascii")
    else:
        data["preview_base64"] = None
    return data


def save_skill(
    req: SaveSkillRequest,
    skills_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    violations = validate_ruby_code_safety(req.ruby_code)
    if violations:
        raise ValueError("SANDBOX_VIOLATION: " + "; ".join(violations))

    safe_id = slugify_skill_id(req.skill_id or req.name_vi)
    folder = _skills_root(skills_dir) / safe_id
    folder.mkdir(parents=True, exist_ok=True)

    now = _utc_now_iso()
    created_at = now
    meta_file = folder / "skill.json"
    if meta_file.exists():
        try:
            old = SkillMetadata.model_validate_json(meta_file.read_text(encoding="utf-8"))
            if old.created_at:
                created_at = old.created_at
        except Exception:
            pass

    keywords = [k.strip() for k in req.keywords if k and k.strip()]
    if not keywords:
        keywords = [normalize_vi_text(req.name_vi)]

    final_ruby = req.ruby_code
    final_params = list(req.parameters)
    if not final_params and req.auto_extract_params:
        transformed_ruby, auto_params = auto_parameterize_ruby(final_ruby)
        if auto_params and not validate_ruby_code_safety(transformed_ruby):
            final_ruby = transformed_ruby
            final_params = auto_params

    meta = SkillMetadata(
        skill_id=safe_id,
        name_vi=req.name_vi.strip(),
        category=req.category,
        description=req.description.strip(),
        keywords=keywords,
        parameters=final_params,
        source=req.source,
        created_at=created_at,
        updated_at=now,
    )
    meta_file.write_text(json.dumps(meta.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "script.rb").write_text(final_ruby.rstrip() + "\n", encoding="utf-8")

    if req.preview_base64:
        raw = req.preview_base64.split(",", 1)[-1] if req.preview_base64.startswith("data:") else req.preview_base64
        (folder / "preview.png").write_bytes(base64.b64decode(raw))

    saved = get_skill(safe_id, include_preview=False, skills_dir=skills_dir)
    assert saved is not None
    return saved


def delete_skill(
    skill_id: str,
    force: bool = False,
    skills_dir: Optional[Path] = None,
) -> bool:
    safe_id = slugify_skill_id(skill_id)
    folder = _skills_root(skills_dir) / safe_id
    meta_file = folder / "skill.json"
    if not folder.exists() or not meta_file.exists():
        return False

    meta = SkillMetadata.model_validate_json(meta_file.read_text(encoding="utf-8"))
    if meta.source == "builtin" and not force:
        raise PermissionError(f"Khong the xoa skill mac dinh '{safe_id}' khi chua bat force=true.")

    shutil.rmtree(folder)
    return True


def render_skill_ruby(
    skill_id: str,
    overrides: Optional[Dict[str, Any]] = None,
    skills_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    skill = get_skill(skill_id, include_preview=False, skills_dir=skills_dir)
    if skill is None:
        raise KeyError(f"Khong tim thay skill '{skill_id}'.")

    raw_overrides = overrides or {}
    resolved: Dict[str, Any] = {}
    param_defs = [SkillParameter.model_validate(p) for p in skill.get("parameters", [])]
    defined_names = {p.name for p in param_defs}

    for p in param_defs:
        val = raw_overrides.get(p.name, p.default)
        resolved[p.name] = _coerce_param_value(p, val)

    # Giữ thêm các key phụ nếu caller truyền chủ đích
    for k, v in raw_overrides.items():
        if k not in defined_names:
            resolved[k] = v

    params_json = json.dumps(resolved, ensure_ascii=False, indent=2)
    preamble = (
        f"# MOC_SKILL: {skill['skill_id']} ({skill['name_vi']})\n"
        "params = JSON.parse(<<~'MOC_PARAMS_JSON')\n"
        f"{params_json}\n"
        "MOC_PARAMS_JSON\n\n"
    )
    rendered_code = preamble + skill["ruby_code"]
    violations = validate_ruby_code_safety(rendered_code)
    if violations:
        raise ValueError("SANDBOX_VIOLATION: " + "; ".join(violations))

    return {
        "skill_id": skill["skill_id"],
        "name_vi": skill["name_vi"],
        "category": skill["category"],
        "resolved_params": resolved,
        "ruby_code": rendered_code,
    }


def extract_skill_param_overrides(
    prompt: str,
    skill_meta: Dict[str, Any],
    selection_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Tự động trích tham số kích thước từ câu lệnh tiếng Việt & Selection đang chọn trong SketchUp."""
    norm = normalize_vi_text(prompt)
    param_names = {p["name"] for p in skill_meta.get("parameters", [])}
    out: Dict[str, Any] = {}

    # 1. Lấy kích thước nền từ Face hoặc BoundingBox đang chọn trong SketchUp (nếu có)
    if isinstance(selection_context, dict):
        faces = selection_context.get("faces") or []
        bounds = selection_context.get("bounds") or {}
        if faces:
            f0 = faces[0]
            fw = f0.get("width_mm")
            fh = f0.get("height_mm")
            if fw and fw > 100.0:
                for k in ("width_mm", "length_mm", "room_w_mm"):
                    if k in param_names:
                        out[k] = float(fw)
            if fh and fh > 100.0:
                for k in ("height_mm", "total_height_mm", "room_d_mm"):
                    if k in param_names and (
                        k != "room_d_mm" or f0.get("plane_orientation") in ("horizontal_up", "horizontal_down")
                    ):
                        out[k] = float(fh)
            center = f0.get("center_mm")
            if isinstance(center, list) and len(center) == 3 and "ceiling_z_mm" in param_names and center[2] > 1800.0:
                out["ceiling_z_mm"] = float(center[2])
        elif bounds:
            bw = bounds.get("w")
            bd = bounds.get("d")
            bh = bounds.get("h")
            if bw and bw > 100.0:
                for k in ("width_mm", "length_mm", "room_w_mm"):
                    if k in param_names:
                        out[k] = float(bw)
            if bd and bd > 100.0 and "room_d_mm" in param_names:
                out["room_d_mm"] = float(bd)
            if bh and bh > 300.0:
                for k in ("height_mm", "total_height_mm"):
                    if k in param_names:
                        out[k] = float(bh)

    # 2. Ghi đè bằng số đo người dùng nêu trực tiếp trong prompt (ưu tiên cao hơn Selection)
    patterns: List[Tuple[str, Tuple[str, ...]]] = [
        (rf"(?:rong|dai|ngang)\s*{_DIM_TOKEN_RE}", ("width_mm", "length_mm", "room_w_mm")),
        (rf"(?:cao|chieu cao|thong tang)\s*{_DIM_TOKEN_RE}", ("height_mm", "total_height_mm", "ceiling_z_mm")),
        (rf"(?:sau)\s*{_DIM_TOKEN_RE}", ("depth_mm", "room_d_mm")),
        (rf"(?:ban kinh|bo cong|bo goc|\br)\s*{_DIM_TOKEN_RE}", ("radius_mm",)),
        (rf"(?:day)\s*{_DIM_TOKEN_RE}", ("thickness_mm",)),
    ]
    for pat, candidate_keys in patterns:
        m = re.search(pat, norm)
        if not m:
            continue
        val = _parse_dim_mm(m.group(1))
        if val is None or val <= 0.0:
            continue
        for k in candidate_keys:
            if k in param_names:
                out[k] = val
                break

    # Hỗ trợ dạng diện tích phòng "4m x 5m" / "4500x3800" cho trần giật cấp
    if "room_w_mm" in param_names and "room_d_mm" in param_names:
        m_rect = re.search(rf"{_DIM_TOKEN_RE}\s*[x*×]\s*{_DIM_TOKEN_RE}", norm)
        if m_rect:
            v1 = _parse_dim_mm(m_rect.group(1))
            v2 = _parse_dim_mm(m_rect.group(2))
            if v1 and v2 and v1 >= 500.0 and v2 >= 500.0:
                out["room_w_mm"] = v1
                out["room_d_mm"] = v2

    # Hướng xoay cầu thang trái/phải
    if "turn" in param_names:
        if "re phai" in norm or "xoay phai" in norm or "ben phai" in norm:
            out["turn"] = "right"
        elif "re trai" in norm or "xoay trai" in norm or "ben trai" in norm:
            out["turn"] = "left"

    # Kiểu cầu thang thẳng / L / U
    if "stair_type" in param_names:
        if "chu u" in norm:
            out["stair_type"] = "u_shape"
        elif "chu l" in norm:
            out["stair_type"] = "l_shape"
        elif "thang" in norm and "cau thang thang" in norm:
            out["stair_type"] = "straight"

    return out


def match_skill(
    prompt: str,
    skills_dir: Optional[Path] = None,
    min_score: float = 1.0,
) -> Optional[Dict[str, Any]]:
    """Tìm Skill khớp nhất trong `library/ruby_skills/` theo từ khóa tiếng Việt."""
    norm_prompt = normalize_vi_text(prompt)
    if not norm_prompt:
        return None

    best_skill: Optional[Dict[str, Any]] = None
    best_score = 0.0

    for item in list_skills(skills_dir=skills_dir):
        score = 0.0
        sid_norm = item["skill_id"].replace("_", " ")
        name_norm = normalize_vi_text(item["name_vi"])

        if sid_norm in norm_prompt or name_norm in norm_prompt:
            score += 4.0

        for kw in item.get("keywords", []):
            kw_norm = normalize_vi_text(kw)
            if not kw_norm:
                continue
            if kw_norm in norm_prompt:
                # Ưu tiên cụm từ khóa dài, rõ nghĩa
                word_cnt = len(kw_norm.split())
                score += 1.0 + 0.5 * max(0, word_cnt - 1)

        if score > best_score:
            best_score = score
            best_skill = item

    if best_skill is None or best_score < min_score:
        return None

    return {
        "skill": best_skill,
        "score": round(best_score, 2),
    }
