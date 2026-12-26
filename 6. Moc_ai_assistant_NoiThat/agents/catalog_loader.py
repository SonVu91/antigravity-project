"""Trình đọc, lọc và kiểm định Catalog Hãng & Vật liệu xưởng MỘC v6.

Đọc 5 tệp JSON chuẩn hóa trong `config/catalogs/`:
- kitchen_hardware.json
- kitchen_appliances.json
- wardrobe_hardware.json
- living_and_bath.json
- workshop_materials.json
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple, Union

from pydantic import BaseModel, Field

from agents.schemas import AuditItem

DEFAULT_BASE_DIR = Path(__file__).resolve().parent.parent

CATALOG_ITEM_FILES: Tuple[str, ...] = (
    "kitchen_hardware.json",
    "kitchen_appliances.json",
    "wardrobe_hardware.json",
    "living_and_bath.json",
)
WORKSHOP_MATERIALS_FILE = "workshop_materials.json"

MountType = Literal[
    "DOOR_MOUNTED",
    "HINGED_DOOR",
    "CUTOUT_TOP",
    "FLOOR_CAVITY",
    "WALL_MOUNT",
    "INTERNAL",
]


class CatalogCutout(BaseModel):
    w: float = Field(..., gt=0.0)
    d: float = Field(..., gt=0.0)
    faucet_clearance_min: Optional[float] = None


class CatalogItem(BaseModel):
    code: str
    brand: str
    role: str
    name_vi: str
    category: str = ""
    cabinet_w_nominal: float = Field(..., ge=0.0)
    inner_w_min: float = Field(..., ge=0.0)
    inner_w_max: Optional[float] = None
    inner_d_min: float = Field(..., ge=0.0)
    inner_h_min: float = Field(..., ge=0.0)
    mount_type: MountType = "INTERNAL"
    cutout_mm: Optional[CatalogCutout] = None
    carcass_rules: Dict[str, Any] = Field(default_factory=dict)
    custom_override_allowed: bool = True


class WorkshopMaterial(BaseModel):
    id: str
    name_vi: str
    brand: str = "PhoThong"
    material_group: str
    abf_material_name: str
    rgb: Tuple[int, int, int]
    alpha: float = Field(default=1.0, ge=0.0, le=1.0)
    corona_preset_name: str


class CatalogBundle(BaseModel):
    items: List[CatalogItem] = Field(default_factory=list)
    materials: List[WorkshopMaterial] = Field(default_factory=list)
    by_code: Dict[str, CatalogItem] = Field(default_factory=dict)
    materials_by_id: Dict[str, WorkshopMaterial] = Field(default_factory=dict)
    categories: List[str] = Field(default_factory=list)


def _resolve_catalog_dir(base_dir: Optional[Path] = None) -> Path:
    root = Path(base_dir) if base_dir is not None else DEFAULT_BASE_DIR
    return root / "config" / "catalogs"


@lru_cache(maxsize=8)
def _load_catalogs_cached(catalog_dir_str: str) -> CatalogBundle:
    catalog_dir = Path(catalog_dir_str)
    if not catalog_dir.is_dir():
        raise FileNotFoundError(f"Không tìm thấy thư mục catalog: {catalog_dir}")

    all_items: List[CatalogItem] = []
    by_code: Dict[str, CatalogItem] = {}
    categories: List[str] = []

    for filename in CATALOG_ITEM_FILES:
        file_path = catalog_dir / filename
        if not file_path.is_file():
            raise FileNotFoundError(f"Thiếu file catalog bắt buộc: {file_path}")
        raw = json.loads(file_path.read_text(encoding="utf-8"))
        category = str(raw.get("category") or file_path.stem)
        categories.append(category)
        for entry in raw.get("items", []):
            data = dict(entry)
            data.setdefault("category", category)
            item = CatalogItem.model_validate(data)
            key = item.code.upper()
            if key in by_code:
                raise ValueError(f"Trùng mã catalog '{item.code}' trong {file_path}")
            all_items.append(item)
            by_code[key] = item

    mat_path = catalog_dir / WORKSHOP_MATERIALS_FILE
    if not mat_path.is_file():
        raise FileNotFoundError(f"Thiếu file vật liệu xưởng bắt buộc: {mat_path}")
    mat_raw = json.loads(mat_path.read_text(encoding="utf-8"))
    categories.append(str(mat_raw.get("category") or mat_path.stem))
    materials: List[WorkshopMaterial] = []
    materials_by_id: Dict[str, WorkshopMaterial] = {}
    for entry in mat_raw.get("items", []):
        mat = WorkshopMaterial.model_validate(entry)
        materials.append(mat)
        materials_by_id[mat.id] = mat

    return CatalogBundle(
        items=all_items,
        materials=materials,
        by_code=by_code,
        materials_by_id=materials_by_id,
        categories=categories,
    )


def load_catalogs(base_dir: Optional[Path] = None) -> CatalogBundle:
    """Đọc và validate toàn bộ 5 file JSON trong `config/catalogs/`."""
    catalog_dir = _resolve_catalog_dir(base_dir).resolve()
    return _load_catalogs_cached(str(catalog_dir))


def get_item_by_code(code: str, base_dir: Optional[Path] = None) -> Optional[CatalogItem]:
    """Tra cứu nhanh 1 mã phụ kiện/thiết bị theo `code` (không phân biệt hoa thường)."""
    if not code:
        return None
    bundle = load_catalogs(base_dir=base_dir)
    return bundle.by_code.get(str(code).strip().upper())


def get_material_by_id(
    mat_id: str,
    base_dir: Optional[Path] = None,
) -> Optional[WorkshopMaterial]:
    """Tra cứu vật liệu xưởng theo `id`."""
    if not mat_id:
        return None
    bundle = load_catalogs(base_dir=base_dir)
    return bundle.materials_by_id.get(str(mat_id).strip())


def list_materials(
    material_group: Optional[str] = None,
    base_dir: Optional[Path] = None,
) -> List[WorkshopMaterial]:
    """Liệt kê vật liệu xưởng, tùy chọn lọc theo `material_group`."""
    bundle = load_catalogs(base_dir=base_dir)
    if not material_group:
        return list(bundle.materials)
    target = material_group.strip().upper()
    return [m for m in bundle.materials if m.material_group.upper() == target]


def _item_fits_width(
    item: CatalogItem,
    cabinet_w: Optional[float] = None,
    inner_w: Optional[float] = None,
    board_thickness: float = 17.0,
) -> bool:
    if inner_w is not None:
        eff_inner_w = float(inner_w)
    elif cabinet_w is not None:
        if item.mount_type == "FLOOR_CAVITY" or item.mount_type == "WALL_MOUNT":
            eff_inner_w = float(cabinet_w)
        else:
            eff_inner_w = float(cabinet_w) - 2.0 * float(board_thickness)
    else:
        return True

    if eff_inner_w + 1e-6 < item.inner_w_min:
        return False
    if item.inner_w_max is not None and eff_inner_w - 1e-6 > item.inner_w_max:
        return False
    return True


def query_items(
    category: Optional[str] = None,
    brand: Optional[str] = None,
    role: Optional[str] = None,
    cabinet_w: Optional[float] = None,
    inner_w: Optional[float] = None,
    board_thickness: float = 17.0,
    base_dir: Optional[Path] = None,
) -> List[CatalogItem]:
    """Lọc danh mục theo category/brand/role và/hoặc kích thước khoang lắp vừa."""
    bundle = load_catalogs(base_dir=base_dir)
    cat_f = category.strip().lower() if category else None
    brand_f = brand.strip().lower() if brand else None
    role_f = role.strip().upper() if role else None

    matched: List[CatalogItem] = []
    for item in bundle.items:
        if cat_f and item.category.lower() != cat_f:
            continue
        if brand_f and item.brand.lower() != brand_f:
            continue
        if role_f and item.role.upper() != role_f:
            continue
        if not _item_fits_width(
            item,
            cabinet_w=cabinet_w,
            inner_w=inner_w,
            board_thickness=board_thickness,
        ):
            continue
        matched.append(item)

    if cabinet_w is not None:
        matched.sort(key=lambda it: (abs(it.cabinet_w_nominal - float(cabinet_w)), it.code))
    return matched


def find_best_item(
    role: str,
    cabinet_w: float,
    brand: Optional[str] = None,
    inner_w: Optional[float] = None,
    board_thickness: float = 17.0,
    base_dir: Optional[Path] = None,
) -> Optional[CatalogItem]:
    """Tìm mã phù hợp nhất cho 1 role & kích thước khoang (ưu tiên hãng chỉ định, rồi fallback mọi hãng)."""
    if brand:
        brand_matches = query_items(
            brand=brand,
            role=role,
            cabinet_w=cabinet_w,
            inner_w=inner_w,
            board_thickness=board_thickness,
            base_dir=base_dir,
        )
        if brand_matches:
            return brand_matches[0]

    any_matches = query_items(
        role=role,
        cabinet_w=cabinet_w,
        inner_w=inner_w,
        board_thickness=board_thickness,
        base_dir=base_dir,
    )
    if any_matches:
        return any_matches[0]

    # Fallback gần nhất theo nominal width cho các thiết bị mở rộng (như SINK/COOKTOP/HOOD)
    all_role = query_items(role=role, base_dir=base_dir)
    fitting_min = [
        it
        for it in all_role
        if (
            (inner_w if inner_w is not None else (cabinet_w if it.mount_type in ("FLOOR_CAVITY", "WALL_MOUNT") else cabinet_w - 2.0 * board_thickness))
            + 1e-6
            >= it.inner_w_min
        )
    ]
    if fitting_min:
        fitting_min.sort(key=lambda it: abs(it.cabinet_w_nominal - cabinet_w))
        return fitting_min[0]
    return None


def validate_item_fit(
    item: Union[CatalogItem, Dict[str, Any]],
    inner_w: float,
    inner_d: float,
    inner_h: float,
    counter_height: Optional[float] = None,
    module_id: Optional[str] = None,
) -> List[AuditItem]:
    """Kiểm định kỹ thuật lọt lòng, chiều sâu, chiều cao & chiều cao mặt đá cho 1 mã Catalog (hoặc Custom)."""
    cat_item = item if isinstance(item, CatalogItem) else CatalogItem.model_validate(item)
    issues: List[AuditItem] = []
    mod_tag = module_id or cat_item.code

    # 1. Kiểm tra chiều rộng lọt lòng tối thiểu (BLOCK)
    if cat_item.inner_w_min > 0.0 and inner_w + 1e-6 < cat_item.inner_w_min:
        deficit = cat_item.inner_w_min - inner_w
        issues.append(
            AuditItem(
                code=f"CATALOG_INNER_W_SHORT:{mod_tag}",
                level="BLOCK",
                module_id=module_id,
                message=(
                    f"Mã {cat_item.code} ({cat_item.name_vi}) yêu cầu lọt lòng rộng >= "
                    f"{cat_item.inner_w_min:.1f}mm, hiện tại chỉ có {inner_w:.1f}mm "
                    f"(thiếu {deficit:.1f}mm)."
                ),
            )
        )
    elif cat_item.inner_w_min > 0.0 and 0.0 <= (inner_w - cat_item.inner_w_min) <= 2.0:
        margin = inner_w - cat_item.inner_w_min
        issues.append(
            AuditItem(
                code=f"CATALOG_INNER_W_TIGHT:{mod_tag}",
                level="WARN",
                module_id=module_id,
                message=(
                    f"Mã {cat_item.code} lắp sát biên rộng (dư {margin:.1f}mm so với tối thiểu "
                    f"{cat_item.inner_w_min:.1f}mm); cần kiểm tra sai số ván."
                ),
            )
        )

    # 2. Kiểm tra vượt quá lọt lòng tối đa (WARN — cần đệm hồi)
    if cat_item.inner_w_max is not None and inner_w - 1e-6 > cat_item.inner_w_max:
        excess = inner_w - cat_item.inner_w_max
        issues.append(
            AuditItem(
                code=f"CATALOG_INNER_W_WIDE:{mod_tag}",
                level="WARN",
                module_id=module_id,
                message=(
                    f"Mã {cat_item.code} tối đa lọt lòng {cat_item.inner_w_max:.1f}mm, "
                    f"hiện tại {inner_w:.1f}mm (dư {excess:.1f}mm — cần đệm gỗ hồi khi lắp)."
                ),
            )
        )

    # 3. Kiểm tra chiều sâu lọt lòng tối thiểu (BLOCK)
    if cat_item.inner_d_min > 0.0 and inner_d + 1e-6 < cat_item.inner_d_min:
        deficit = cat_item.inner_d_min - inner_d
        issues.append(
            AuditItem(
                code=f"CATALOG_INNER_D_SHORT:{mod_tag}",
                level="BLOCK",
                module_id=module_id,
                message=(
                    f"Mã {cat_item.code} ({cat_item.name_vi}) yêu cầu sâu lọt lòng >= "
                    f"{cat_item.inner_d_min:.1f}mm, hiện tại chỉ có {inner_d:.1f}mm "
                    f"(thiếu {deficit:.1f}mm)."
                ),
            )
        )

    # 4. Kiểm tra chiều cao lọt lòng tối thiểu (BLOCK)
    if cat_item.inner_h_min > 0.0 and inner_h + 1e-6 < cat_item.inner_h_min:
        deficit = cat_item.inner_h_min - inner_h
        issues.append(
            AuditItem(
                code=f"CATALOG_INNER_H_SHORT:{mod_tag}",
                level="BLOCK",
                module_id=module_id,
                message=(
                    f"Mã {cat_item.code} ({cat_item.name_vi}) yêu cầu cao lọt lòng >= "
                    f"{cat_item.inner_h_min:.1f}mm, hiện tại chỉ có {inner_h:.1f}mm "
                    f"(thiếu {deficit:.1f}mm)."
                ),
            )
        )

    # 5. Kiểm tra chiều cao mặt đá tối thiểu theo carcass_rules (VD: Máy rửa bát >= 850mm)
    min_counter_h = cat_item.carcass_rules.get("min_counter_height")
    if min_counter_h is not None and counter_height is not None:
        min_ch = float(min_counter_h)
        if float(counter_height) + 1e-6 < min_ch:
            deficit = min_ch - float(counter_height)
            issues.append(
                AuditItem(
                    code=f"CATALOG_COUNTER_H_SHORT:{mod_tag}",
                    level="BLOCK",
                    module_id=module_id,
                    message=(
                        f"Mã {cat_item.code} ({cat_item.name_vi}) yêu cầu mặt đá >= "
                        f"{min_ch:.1f}mm, hiện tại {float(counter_height):.1f}mm "
                        f"(thiếu {deficit:.1f}mm)."
                    ),
                )
            )

    return issues
