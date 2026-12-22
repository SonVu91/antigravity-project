"""Quản lý vật liệu Corona 9 và Chamfer cho khối BOX phẳng.

Thuần Python 3.9 stdlib (0 thư viện ngoài).
"""

from __future__ import annotations

from typing import Any, Dict

MATERIAL_PRESETS: Dict[str, Dict[str, Any]] = {
    "MDF_THUNG": {
        "rgb": (215, 200, 180),
        "roughness": 0.65,
        "is_glass": False,
        "use_round_edges": False,
    },
    "MDF_CANH": {
        "rgb": (235, 230, 222),
        "roughness": 0.45,
        "is_glass": False,
        "use_round_edges": False,
    },
    "CANH_KINH": {
        "rgb": (200, 220, 230),
        "roughness": 0.05,
        "is_glass": True,
        "use_round_edges": False,
    },
    "DA_OP": {
        "rgb": (240, 238, 234),
        "roughness": 0.20,
        "is_glass": False,
        "use_round_edges": True,
    },
    "LED": {
        "rgb": (255, 240, 200),
        "roughness": 0.30,
        "is_glass": False,
        "use_round_edges": False,
    },
}

_DEFAULT_PRESET: Dict[str, Any] = {
    "rgb": (200, 200, 200),
    "roughness": 0.50,
    "is_glass": False,
    "use_round_edges": False,
}


def _make_color(rt: Any, rgb: tuple) -> Any:
    r, g, b = rgb
    if hasattr(rt, "Color"):
        return rt.Color(r, g, b)
    return (r, g, b)


def _find_existing_material(rt: Any, mat_name: str) -> Any:
    scene_materials = getattr(rt, "sceneMaterials", None)
    if not scene_materials:
        return None
    for mat in scene_materials:
        if getattr(mat, "name", None) == mat_name:
            return mat
    return None


def _apply_preset_properties(rt: Any, mat: Any, preset: Dict[str, Any]) -> None:
    color = _make_color(rt, preset["rgb"])
    if hasattr(mat, "baseColor"):
        setattr(mat, "baseColor", color)
    elif hasattr(mat, "diffuse"):
        setattr(mat, "diffuse", color)

    roughness = float(preset["roughness"])
    if hasattr(mat, "baseRoughness"):
        setattr(mat, "baseRoughness", roughness)
    elif hasattr(mat, "roughness"):
        setattr(mat, "roughness", roughness)

    if preset.get("is_glass"):
        if hasattr(mat, "refractionAmount"):
            setattr(mat, "refractionAmount", 0.9)
        elif hasattr(mat, "opacity"):
            setattr(mat, "opacity", 35.0)

    if preset.get("use_round_edges") and hasattr(rt, "CoronaRoundEdgesTex"):
        round_tex = rt.CoronaRoundEdgesTex(radius=1.5)
        for attr_name in ("baseBumpTexmap", "baseBump", "texmapBump"):
            if hasattr(mat, attr_name):
                setattr(mat, attr_name, round_tex)
                break


def get_or_create_material(rt: Any, material_group: str) -> Any:
    """Tìm hoặc tạo vật liệu Corona 9 chuẩn `MOC_MAT_<material_group>`."""
    group_key = str(material_group or "DEFAULT").strip() or "DEFAULT"
    mat_name = f"MOC_MAT_{group_key}"
    existing = _find_existing_material(rt, mat_name)
    if existing is not None:
        return existing

    if hasattr(rt, "CoronaPhysicalMtl"):
        mat = rt.CoronaPhysicalMtl(name=mat_name)
    elif hasattr(rt, "CoronaMtl"):
        mat = rt.CoronaMtl(name=mat_name)
    elif hasattr(rt, "Standardmaterial"):
        mat = rt.Standardmaterial(name=mat_name)
    else:
        raise RuntimeError(f"Môi trường 3ds Max không hỗ trợ khởi tạo vật liệu cho '{mat_name}'.")

    preset = MATERIAL_PRESETS.get(group_key, _DEFAULT_PRESET)
    _apply_preset_properties(rt, mat, preset)

    scene_materials = getattr(rt, "sceneMaterials", None)
    if isinstance(scene_materials, list) and mat not in scene_materials:
        scene_materials.append(mat)
    return mat


def apply_chamfer_for_box(rt: Any, node: Any, amount_mm: float = 0.8) -> bool:
    """Gắn modifier Chamfer (Smooth Chamfers Only, 30°) chỉ cho khối BOX phẳng."""
    if not (hasattr(rt, "Chamfer") and hasattr(rt, "addModifier")):
        return False
    mod = rt.Chamfer(amount=float(amount_mm), smooth=True, smoothThreshold=30.0)
    if hasattr(mod, "amount"):
        setattr(mod, "amount", float(amount_mm))
    if hasattr(mod, "smooth"):
        setattr(mod, "smooth", True)
    if hasattr(mod, "smoothThreshold"):
        setattr(mod, "smoothThreshold", 30.0)
    rt.addModifier(node, mod)
    return True
