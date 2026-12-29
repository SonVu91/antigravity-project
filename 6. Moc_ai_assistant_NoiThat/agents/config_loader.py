"""Tháp kế thừa tham số 4 tầng (v5.5.1): Standard < Factory < Boss < CabinetOverrides.

Hỗ trợ ghi đè cấp khoang (`module_overrides`) thông qua `resolve_module_params`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from agents.schemas import CabinetSpec, FactoryProfile, ModuleSpec

DEFAULT_BASE_DIR = Path(__file__).resolve().parent.parent


def _resolve_base_dir(base_dir: Optional[Path] = None) -> Path:
    return Path(base_dir) if base_dir is not None else DEFAULT_BASE_DIR


def load_standards(base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Đọc chuẩn kỹ thuật ngành từ `config/furniture_standards.json` (Tầng 1)."""
    path = _resolve_base_dir(base_dir) / "config" / "furniture_standards.json"
    if not path.is_file():
        raise FileNotFoundError(f"Không tìm thấy file chuẩn kỹ thuật: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"furniture_standards.json phải là JSON object: {path}")
    return data


def load_factory_profile(profile_id: str, base_dir: Optional[Path] = None) -> FactoryProfile:
    """Đọc và validate hồ sơ xưởng từ `config/factory_profiles/<profile_id>.json` (Tầng 2)."""
    path = _resolve_base_dir(base_dir) / "config" / "factory_profiles" / f"{profile_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"Không tìm thấy factory profile '{profile_id}': {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON không hợp lệ trong factory profile '{profile_id}': {exc}") from exc
    return FactoryProfile.model_validate(raw)


def load_boss_style_rules(base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Đọc thói quen thiết kế của chủ xưởng từ `config/boss_style_rules.json` (Tầng 3)."""
    path = _resolve_base_dir(base_dir) / "config" / "boss_style_rules.json"
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return {}
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"boss_style_rules.json phải là JSON object: {path}")
    return data


def resolve_cabinet_params(spec: CabinetSpec, base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Gộp tham số theo thứ tự ưu tiên: Standard < Factory < Boss < CabinetOverrides."""
    root = _resolve_base_dir(base_dir)
    resolved: Dict[str, Any] = {}

    # Tầng 1: Standard (global + theo hệ tủ)
    standards = load_standards(base_dir=root)
    if isinstance(standards.get("global"), dict):
        resolved.update(standards["global"])
    if isinstance(standards.get(spec.cabinet_type), dict):
        resolved.update(standards[spec.cabinet_type])

    # Tầng 2: Factory Profile
    factory = load_factory_profile(spec.factory_profile, base_dir=root)
    factory_map: Dict[str, Any] = {
        "board_thickness": factory.board_thickness,
        "back_panel_thickness": factory.back_panel_thickness,
        "exposed_panel_mode": factory.exposed_panel_mode,
        "stone_front_overhang": factory.stone_front_overhang,
        "corner_filler_base": factory.corner_filler_base,
        "corner_filler_upper": factory.corner_filler_upper,
    }
    if spec.cabinet_type != "wardrobe":
        factory_map["plinth_height"] = factory.default_plinth_height
        factory_map["top_filler"] = factory.default_top_filler
    resolved.update(factory_map)

    # Tầng 3: Boss Style Rules (bỏ qua khóa có giá trị None)
    boss_rules = load_boss_style_rules(base_dir=root)
    for section in ("global", spec.cabinet_type):
        section_data = boss_rules.get(section)
        if isinstance(section_data, dict):
            for key, value in section_data.items():
                if value is not None:
                    resolved[key] = value

    # Tầng 4: Cabinet Overrides (chỉ ghi đè các trường được chỉ định & khác None)
    overrides_explicit = spec.overrides.model_dump(exclude_none=True, exclude_unset=True)
    resolved.update(overrides_explicit)

    # Bảo đảm các khóa mặc định từ CabinetOverrides luôn tồn tại nếu chưa có ở các tầng dưới
    overrides_all = spec.overrides.model_dump(exclude_none=True)
    for key, value in overrides_all.items():
        resolved.setdefault(key, value)

    # Bảo đảm các bất biến đầu ra
    resolved["ceiling_height"] = spec.ceiling_height
    resolved["door_type"] = spec.overrides.door_type or resolved.get("door_type") or "HINGED"
    return resolved


def resolve_module_params(cabinet_params: Dict[str, Any], module: ModuleSpec) -> Dict[str, Any]:
    """Trộn `module.module_overrides` vào bản sao tham số cấp tủ cho từng khoang."""
    merged = dict(cabinet_params)
    for key, value in module.module_overrides.items():
        if value is not None:
            merged[key] = value
    return merged
