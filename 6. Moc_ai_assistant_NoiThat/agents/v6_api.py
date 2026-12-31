"""FastAPI Router MỘC v6 (`/v6/*`) phục vụ trực tiếp Plugin SketchUp `MỘC Studio` (UI::HtmlDialog).

6 endpoint cốt lõi:
- `GET  /v6/catalog`       : Toàn bộ 4 bộ catalog phụ kiện/thiết bị + workshop_materials + danh sách hãng.
- `POST /v6/solve`         : Tự chia 2 phương án `PA1_BALANCED` & `PA2_WIDE_BAYS` kèm kiểm định kỹ thuật.
- `POST /v6/rebalance`     : Bù trừ kích thước khi người dùng sửa 1 khoang + `validate_item_fit` từng khoang.
- `POST /v6/build_payload` : Compile -> AABB Gate -> ABF Pre-Flight Gate -> ánh xạ màu RGB -> payload Ruby.
- `POST /v6/export_bom`    : Xuất báo cáo BOM (CSV UTF-8-SIG + JSON).
- `POST /v6/export_mep_2d` : Xuất Tờ chốt mặt đứng 2D + Điểm chờ MEP (SVG + HTML sẵn in PDF).
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from agents.ai_renderer import LIGHTING_PRESETS, RENDER_STYLE_PRESETS, render_viewport
from agents.auto_solver import (
    WARDROBE_PRESETS,
    _rebuild_wardrobe_upper_modules,
    add_module_in_spec,
    build_wardrobe_quick_combo,
    delete_or_merge_module,
    flip_wardrobe_spec,
    move_module_in_spec,
    rebalance_on_width_edit,
    solve_layout,
)
from agents.bom_mep_exporter import export_bom_report, export_mep_2d_sheet, export_mep_cad_sheet
from agents.catalog_loader import get_item_by_code, get_material_by_id, load_catalogs, validate_item_fit
from agents.floorplan_reader import parse_floorplan_file
from agents.moc_geo_catalog import get_moc_geo_catalog
from agents.schemas import CabinetSpec, ModuleSpec
from agents.skp_exporter import (
    DEFAULT_EXPORTS_DIR,
    build_abf_export_payload,
    sanitize_ascii_filename,
    validate_abf_payload,
)
from agents.universal_engine import check_aabb_overlaps, compile_universal
from agents.v6_nl_planner import parse_vietnamese_command

BASE_DIR = Path(__file__).resolve().parent.parent

router = APIRouter(prefix="/v6", tags=["moc-v6"])


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------

class V6SolveRequest(BaseModel):
    cabinet_type: str = Field(..., description="'kitchen', 'wardrobe', 'tv_unit', hoặc 'vanity'")
    total_width: float = Field(..., gt=0.0)
    depth: Optional[float] = Field(default=None, gt=0.0)
    height: float = Field(default=2700.0, gt=0.0)
    brand: str = Field(default="Eurogold")
    required_features: Optional[List[str]] = None
    locked_widths: Optional[Dict[str, float]] = None
    custom_items: Optional[Dict[str, str]] = None
    shape: Literal["I_SHAPE", "L_SHAPE"] = "I_SHAPE"
    segment2_width: Optional[float] = Field(default=None, gt=0.0)
    tv_code: Optional[str] = None
    include_soundbar: bool = False
    basin_code: Optional[str] = None
    include_mirror: bool = True
    l_direction: Literal["RIGHT", "LEFT"] = "RIGHT"
    upper_ceiling_depth: Optional[float] = None
    kitchen_handle_mode: Literal["HANDLELESS", "HANDLES"] = "HANDLELESS"
    include_3d_appliances: bool = True
    corner_filler_mm: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    fridge_position: Literal["LEFT", "RIGHT"] = "LEFT"
    fridge_width: Optional[float] = Field(default=None, gt=0.0)
    fridge_height: Optional[float] = Field(default=None, gt=0.0)
    fridge_depth: Optional[float] = Field(default=None, gt=0.0)
    fridge_is_cavity: bool = False
    pantry_position: Literal["AUTO", "LEFT", "RIGHT", "BESIDE_FRIDGE"] = "AUTO"
    pantry_width: Optional[float] = Field(default=None, gt=0.0)
    pantry_depth: Optional[float] = Field(default=None, gt=0.0)
    pantry_door_style: Literal["SOLID", "GLASS_FRAME_80"] = "SOLID"
    pantry_interior: Literal["SHELVES_5", "PULLOUT_6_TIER"] = "SHELVES_5"
    oven_placement: Literal["BASE", "TOWER"] = "BASE"
    oven_width: Optional[float] = Field(default=None, gt=0.0)
    oven_height: Optional[float] = Field(default=None, gt=0.0)
    wardrobe_door_style: Literal["WOOD_HINGED", "GLASS_ALUMINUM_20", "GLASS_FRAME_80"] = "WOOD_HINGED"
    wardrobe_led_mode: Literal["NONE", "HORIZONTAL", "VERTICAL", "BOTH"] = "HORIZONTAL"
    wardrobe_end_shelf_side: Literal["NONE", "LEFT", "RIGHT", "BOTH"] = "NONE"
    wardrobe_end_shelf_width: float = Field(default=350.0, ge=200.0, le=500.0)
    wardrobe_end_shelf_levels: int = Field(default=5, ge=3, le=7)
    wardrobe_lower_handle_mode: Literal["HANDLE", "BEVELED_45"] = "HANDLE"
    wardrobe_door_type: Literal["HINGED", "SLIDING"] = "HINGED"
    wardrobe_full_height: bool = True
    wardrobe_upper_door_style: Literal["BEVELED_45", "HANDLE"] = "BEVELED_45"
    wardrobe_upper_door_mode: Literal["AUTO", "FLIP_UP", "HINGED"] = "AUTO"
    wardrobe_plinth_height: float = Field(default=60.0, ge=0.0, le=150.0)
    wardrobe_rounded_style: Literal["OPEN_CURVED", "SOLID_FULL", "CUTOUT_MID"] = "SOLID_FULL"
    wardrobe_rounded_radius: float = Field(default=120.0, ge=30.0, le=300.0)
    wardrobe_rounded_lower_height: float = Field(default=850.0, ge=400.0, le=1400.0)
    wardrobe_rounded_lower_mode: Literal["HINGED_BEVELED", "DRAWERS_3"] = "HINGED_BEVELED"
    left_wall_filler: float = Field(default=0.0, ge=0.0, le=300.0)
    right_wall_filler: float = Field(default=0.0, ge=0.0, le=300.0)
    wardrobe_preset: Optional[str] = None


class V6WardrobeQuickComboRequest(BaseModel):
    total_width: float = Field(..., gt=0.0)
    depth: float = Field(default=600.0, gt=0.0)
    height: float = Field(default=2700.0, gt=0.0)
    door_type: Literal["HINGED", "SLIDING"] = "HINGED"
    left_end_type: Literal["NONE", "OPEN_SHELF", "END_CURVED_SHELF"] = "NONE"
    left_end_width: float = Field(default=350.0, ge=200.0, le=500.0)
    center_bays: int = Field(default=3, ge=1, le=8)
    glass_count: int = Field(default=0, ge=0, le=8)
    right_end_type: Literal["NONE", "OPEN_SHELF", "END_CURVED_SHELF"] = "NONE"
    right_end_width: float = Field(default=350.0, ge=200.0, le=500.0)
    wardrobe_door_style: Literal["WOOD_HINGED", "GLASS_ALUMINUM_20", "GLASS_FRAME_80"] = "WOOD_HINGED"
    wardrobe_led_mode: Literal["NONE", "HORIZONTAL", "VERTICAL", "BOTH"] = "HORIZONTAL"
    wardrobe_lower_handle_mode: Literal["HANDLE", "BEVELED_45"] = "HANDLE"
    wardrobe_full_height: bool = True
    wardrobe_upper_door_style: Literal["BEVELED_45", "HANDLE"] = "BEVELED_45"
    wardrobe_upper_door_mode: Literal["AUTO", "FLIP_UP", "HINGED"] = "AUTO"
    wardrobe_plinth_height: float = Field(default=60.0, ge=0.0, le=150.0)
    wardrobe_rounded_style: Literal["OPEN_CURVED", "SOLID_FULL", "CUTOUT_MID"] = "SOLID_FULL"
    wardrobe_rounded_radius: float = Field(default=120.0, ge=30.0, le=300.0)
    wardrobe_rounded_lower_height: float = Field(default=850.0, ge=400.0, le=1400.0)
    wardrobe_rounded_lower_mode: Literal["HINGED_BEVELED", "DRAWERS_3"] = "HINGED_BEVELED"
    wardrobe_end_shelf_levels: int = Field(default=5, ge=3, le=7)
    left_wall_filler: float = Field(default=0.0, ge=0.0, le=300.0)
    right_wall_filler: float = Field(default=0.0, ge=0.0, le=300.0)
    room_name: str = Field(default="Phòng Ngủ")


class V6WardrobeSpecRequest(BaseModel):
    spec: CabinetSpec
    sync_upper: bool = True


class V6RenderRequest(BaseModel):
    viewport_base64: str = Field(..., min_length=8)
    reference_base64: Optional[str] = None
    style_id: str = Field(default="modern_warm")
    lighting_id: str = Field(default="daylight_natural")
    mode: Literal["gemini_api", "flow_handoff"] = "gemini_api"
    user_notes: str = Field(default="")
    preserve_geometry: bool = True
    cabinet_summary: str = Field(default="")
    output_dir: Optional[str] = None


class V6RebalanceRequest(BaseModel):
    spec: CabinetSpec
    module_id: str
    new_width: float = Field(..., gt=0.0)
    locked_ids: Optional[List[str]] = None
    brand: str = Field(default="Eurogold")


class V6DeleteModuleRequest(BaseModel):
    spec: CabinetSpec
    module_id: str
    mode: Literal["merge_left", "merge_right", "delete_rebalance"] = "delete_rebalance"
    locked_ids: Optional[List[str]] = None
    brand: str = Field(default="Eurogold")


class V6MoveModuleRequest(BaseModel):
    spec: CabinetSpec
    source_id: str
    target_id: str
    locked_ids: Optional[List[str]] = None
    brand: str = Field(default="Eurogold")


class V6AddModuleRequest(BaseModel):
    spec: CabinetSpec
    anchor_module_id: str
    role: str = Field(default="BASE_STORAGE")
    width: float = Field(default=450.0, gt=0.0)
    position: Literal["BEFORE", "AFTER"] = "AFTER"
    locked_ids: Optional[List[str]] = None
    brand: str = Field(default="Eurogold")
    oven_height: float = Field(default=380.0, gt=0.0)
    pantry_depth: float = Field(default=600.0, gt=0.0)
    pantry_door_style: Literal["SOLID", "GLASS_FRAME_80"] = "SOLID"
    pantry_interior: Literal["SHELVES_5", "PULLOUT_6_TIER"] = "SHELVES_5"


class V6BuildPayloadRequest(BaseModel):
    spec: CabinetSpec
    material_preset_id: Optional[str] = None
    carcass_material_id: Optional[str] = None
    door_material_id: Optional[str] = None
    back_thickness_mm: float = Field(default=8.0, gt=0.0)


class V6ExportRequest(BaseModel):
    spec: CabinetSpec
    output_dir: Optional[str] = None
    branch_filter: Optional[str] = None


class V6OpenFileRequest(BaseModel):
    path: str = Field(..., min_length=3)


class V6ParseFloorplanRequest(BaseModel):
    filename: str = Field(..., min_length=1)
    file_base64: str = Field(..., min_length=4)
    min_wall_mm: float = Field(default=600.0, gt=0.0)
    page_index: int = Field(default=0, ge=0)


class V6PlanFromTextRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    use_ai: bool = False
    auto_solve: bool = True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _validate_spec_modules_fit(spec: CabinetSpec) -> Dict[str, Any]:
    """Chạy `validate_item_fit` trên từng khoang có `hardware_code` và tổng hợp trạng thái."""
    seg_map = {s.id: s for s in spec.placement.segments}
    seg0 = spec.placement.segments[0]
    board_t = 17.0
    back_recess = 18.0  # 10mm recess + 8mm back
    has_dw = any(str(m.role).upper() == "DISHWASHER" for m in spec.modules if m.tier in ("BASE", "FULL"))
    counter_h = float(spec.overrides.counter_height or (850.0 if has_dw else 820.0))
    total_h = float(spec.overrides.total_height or spec.ceiling_height or 2700.0)

    module_validations: Dict[str, List[Dict[str, Any]]] = {}
    all_issues: List[Dict[str, Any]] = []

    for mod in spec.modules:
        mod_issues: List[Dict[str, Any]] = []
        if mod.hardware_code:
            cat_item = get_item_by_code(mod.hardware_code, base_dir=BASE_DIR)
            if cat_item is not None:
                seg = seg_map.get(mod.segment_id, seg0)
                if cat_item.mount_type in ("FLOOR_CAVITY", "WALL_MOUNT"):
                    role_u = str(mod.role or "").strip().upper()
                    if role_u == "FRIDGE":
                        inner_w = max(0.0, float(mod.width) - 2.0 * board_t)
                    elif role_u == "DISHWASHER" and float(mod.width) >= 615.0:
                        inner_w = max(0.0, float(mod.width) - board_t)
                    else:
                        inner_w = float(mod.width)
                else:
                    inner_w = float(mod.width) - 2.0 * board_t

                depth = float(seg.upper_depth if mod.tier == "UPPER" else seg.base_depth)
                if cat_item.mount_type in ("FLOOR_CAVITY", "WALL_MOUNT"):
                    inner_d = max(depth, cat_item.inner_d_min)
                else:
                    inner_d = max(0.0, depth - board_t - 2.0 - back_recess)

                if spec.cabinet_type == "kitchen":
                    if mod.tier == "TALL":
                        inner_h = max(0.0, total_h - 50.0 - 100.0 - 2.0 * board_t)
                    elif mod.tier == "UPPER":
                        inner_h = max(0.0, total_h - 50.0 - (counter_h + 620.0) - 2.0 * board_t)
                    elif cat_item.mount_type == "FLOOR_CAVITY":
                        inner_h = counter_h - 20.0
                    else:
                        inner_h = max(0.0, (counter_h - 20.0) - 100.0 - 2.0 * board_t)
                elif spec.cabinet_type == "vanity":
                    if mod.tier == "UPPER":
                        inner_h = max(cat_item.inner_h_min, 700.0)
                    else:
                        inner_h = max(0.0, 520.0 - 2.0 * board_t)
                        inner_d = max(0.0, depth - board_t - 2.0)
                elif spec.cabinet_type == "tv_unit":
                    inner_h = max(cat_item.inner_h_min, 600.0)
                else:
                    inner_h = max(0.0, total_h - 80.0 - 50.0 - 500.0 - 2.0 * board_t)

                audit_list = validate_item_fit(
                    item=cat_item,
                    inner_w=inner_w,
                    inner_d=inner_d,
                    inner_h=inner_h,
                    counter_height=counter_h if spec.cabinet_type == "kitchen" else None,
                    module_id=mod.id,
                )
                for a in audit_list:
                    d = a.model_dump(mode="json")
                    mod_issues.append(d)
                    all_issues.append(d)

        module_validations[mod.id] = mod_issues

    if any(i["level"] == "BLOCK" for i in all_issues):
        status = "BLOCK"
    elif any(i["level"] == "WARN" for i in all_issues):
        status = "WARN"
    else:
        status = "OK"

    return {
        "status": status,
        "issues": all_issues,
        "by_module": module_validations,
    }


def _build_material_color_map(
    material_preset_id: Optional[str] = None,
    carcass_material_id: Optional[str] = None,
    door_material_id: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Tạo bảng ánh xạ màu RGB/alpha cho từng tên vật liệu ABF từ `workshop_materials.json`."""
    bundle = load_catalogs(base_dir=BASE_DIR)
    color_map: Dict[str, Dict[str, Any]] = {}

    # Nạp màu mặc định đầu tiên cho mỗi `abf_material_name`
    for mat in bundle.materials:
        if mat.abf_material_name not in color_map:
            color_map[mat.abf_material_name] = {
                "id": mat.id,
                "name_vi": mat.name_vi,
                "rgb": list(mat.rgb),
                "alpha": float(mat.alpha),
                "corona_preset_name": mat.corona_preset_name,
            }

    # Ghi đè theo lựa chọn người dùng (material_preset_id ưu tiên áp lên abf_material_name tương ứng)
    for mid in (material_preset_id, carcass_material_id, door_material_id):
        if not mid:
            continue
        chosen = get_material_by_id(mid, base_dir=BASE_DIR)
        if chosen is not None:
            color_map[chosen.abf_material_name] = {
                "id": chosen.id,
                "name_vi": chosen.name_vi,
                "rgb": list(chosen.rgb),
                "alpha": float(chosen.alpha),
                "corona_preset_name": chosen.corona_preset_name,
            }

    return color_map


def _resolve_export_dir(spec: CabinetSpec, output_dir: Optional[str]) -> Path:
    if output_dir:
        return Path(output_dir)
    safe_id = sanitize_ascii_filename(spec.moc_cabinet_id)
    return DEFAULT_EXPORTS_DIR / safe_id


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/moc_geo/catalog")
def get_v6_moc_geo_catalog() -> Dict[str, Any]:
    """Trả danh mục 4 trụ cột & 10 hàm nguyên thủy của MocGeo Ruby SDK (MỘC v6.5 GĐ B)."""
    return get_moc_geo_catalog()


@router.get("/catalog")
def get_v6_catalog() -> Dict[str, Any]:
    """Trả toàn bộ 4 bộ catalog phụ kiện/thiết bị + workshop_materials + danh sách hãng."""
    bundle = load_catalogs(base_dir=BASE_DIR)
    items_by_category: Dict[str, List[Dict[str, Any]]] = {}
    brands_set = set()

    for it in bundle.items:
        brands_set.add(it.brand)
        items_by_category.setdefault(it.category, []).append(it.model_dump(mode="json"))

    return {
        "categories": bundle.categories,
        "brands": sorted(brands_set),
        "total_items": len(bundle.items),
        "items": [it.model_dump(mode="json") for it in bundle.items],
        "items_by_category": items_by_category,
        "materials": [m.model_dump(mode="json") for m in bundle.materials],
    }


@router.post("/solve")
def post_v6_solve(req: V6SolveRequest) -> Dict[str, Any]:
    """Tự chia 2 phương án `PA1_BALANCED` & `PA2_WIDE_BAYS` kèm thông tin khoang & kiểm định kỹ thuật."""
    try:
        plans = solve_layout(
            cabinet_type=req.cabinet_type,
            total_width=req.total_width,
            depth=req.depth,
            height=req.height,
            brand=req.brand,
            required_features=req.required_features,
            locked_widths=req.locked_widths,
            custom_items=req.custom_items,
            base_dir=BASE_DIR,
            shape=req.shape,
            segment2_width=req.segment2_width,
            tv_code=req.tv_code,
            include_soundbar=req.include_soundbar,
            basin_code=req.basin_code,
            include_mirror=req.include_mirror,
            l_direction=req.l_direction,
            upper_ceiling_depth=req.upper_ceiling_depth,
            kitchen_handle_mode=req.kitchen_handle_mode,
            include_3d_appliances=req.include_3d_appliances,
            corner_filler_mm=req.corner_filler_mm,
            fridge_position=req.fridge_position,
            fridge_width=req.fridge_width,
            fridge_height=req.fridge_height,
            fridge_depth=req.fridge_depth,
            fridge_is_cavity=req.fridge_is_cavity,
            pantry_position=req.pantry_position,
            pantry_width=req.pantry_width,
            pantry_depth=req.pantry_depth,
            pantry_door_style=req.pantry_door_style,
            pantry_interior=req.pantry_interior,
            oven_placement=req.oven_placement,
            oven_width=req.oven_width,
            oven_height=req.oven_height,
            wardrobe_door_style=req.wardrobe_door_style,
            wardrobe_led_mode=req.wardrobe_led_mode,
            wardrobe_end_shelf_side=req.wardrobe_end_shelf_side,
            wardrobe_end_shelf_width=req.wardrobe_end_shelf_width,
            wardrobe_end_shelf_levels=req.wardrobe_end_shelf_levels,
            wardrobe_lower_handle_mode=req.wardrobe_lower_handle_mode,
            wardrobe_door_type=req.wardrobe_door_type,
            wardrobe_full_height=req.wardrobe_full_height,
            wardrobe_upper_door_style=req.wardrobe_upper_door_style,
            wardrobe_rounded_style=req.wardrobe_rounded_style,
            wardrobe_rounded_radius=req.wardrobe_rounded_radius,
            wardrobe_rounded_lower_height=req.wardrobe_rounded_lower_height,
            wardrobe_rounded_lower_mode=req.wardrobe_rounded_lower_mode,
            left_wall_filler=req.left_wall_filler,
            right_wall_filler=req.right_wall_filler,
            wardrobe_preset=req.wardrobe_preset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    enriched_plans: Dict[str, Any] = {}
    for variant, spec in plans.items():
        if req.cabinet_type == "wardrobe":
            spec.overrides.wardrobe_upper_door_mode = req.wardrobe_upper_door_mode
            spec.overrides.plinth_height = float(req.wardrobe_plinth_height)
        compiled = compile_universal(spec, base_dir=BASE_DIR)
        fit_validation = _validate_spec_modules_fit(spec)
        enriched_plans[variant] = {
            "variant": variant,
            "spec": spec.model_dump(mode="json"),
            "audit_status": compiled.audit_report.status,
            "audit_items": [a.model_dump(mode="json") for a in compiled.audit_report.items],
            "validation": fit_validation,
            "elevations": compiled.summary_2d.elevations,
            "parts": [p.model_dump(mode="json") for p in compiled.parts],
            "total_parts": len(compiled.parts),
        }

    return {
        "cabinet_type": req.cabinet_type,
        "total_width": req.total_width,
        "plans": enriched_plans,
    }


@router.post("/rebalance")
def post_v6_rebalance(req: V6RebalanceRequest) -> Dict[str, Any]:
    """Bù trừ kích thước khi người dùng sửa 1 khoang + `validate_item_fit` từng khoang."""
    try:
        updated_spec = rebalance_on_width_edit(
            spec=req.spec,
            module_id=req.module_id,
            new_width=req.new_width,
            locked_ids=req.locked_ids,
            brand=req.brand,
            base_dir=BASE_DIR,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    fit_validation = _validate_spec_modules_fit(updated_spec)
    compiled = compile_universal(updated_spec, base_dir=BASE_DIR)

    return {
        "spec": updated_spec.model_dump(mode="json"),
        "audit_status": compiled.audit_report.status,
        "audit_items": [a.model_dump(mode="json") for a in compiled.audit_report.items],
        "validation": fit_validation,
        "elevations": compiled.summary_2d.elevations,
        "parts": [p.model_dump(mode="json") for p in compiled.parts],
        "total_parts": len(compiled.parts),
    }


@router.get("/wardrobe/presets")
def get_v6_wardrobe_presets() -> Dict[str, Any]:
    """Trả danh sách 6 mẫu Preset Tủ Áo nhanh (kế thừa 3ds Max)."""
    return {
        "presets": [{"id": pid, "label": lbl} for pid, lbl in WARDROBE_PRESETS],
    }


@router.post("/wardrobe/quick_combo")
def post_v6_wardrobe_quick_combo(req: V6WardrobeQuickComboRequest) -> Dict[str, Any]:
    """Tạo tổ hợp Tủ Áo nhanh 1 dòng (Đầu trái / Giữa / Kính / Đầu phải) + biên dịch parts thật."""
    try:
        spec = build_wardrobe_quick_combo(
            total_width=req.total_width,
            depth=req.depth,
            height=req.height,
            door_type=req.door_type,
            left_end_type=req.left_end_type,
            left_end_width=req.left_end_width,
            center_bays=req.center_bays,
            glass_count=req.glass_count,
            right_end_type=req.right_end_type,
            right_end_width=req.right_end_width,
            wardrobe_door_style=req.wardrobe_door_style,
            wardrobe_led_mode=req.wardrobe_led_mode,
            wardrobe_lower_handle_mode=req.wardrobe_lower_handle_mode,
            wardrobe_full_height=req.wardrobe_full_height,
            wardrobe_upper_door_style=req.wardrobe_upper_door_style,
            wardrobe_rounded_style=req.wardrobe_rounded_style,
            wardrobe_rounded_radius=req.wardrobe_rounded_radius,
            wardrobe_rounded_lower_height=req.wardrobe_rounded_lower_height,
            wardrobe_rounded_lower_mode=req.wardrobe_rounded_lower_mode,
            wardrobe_end_shelf_levels=req.wardrobe_end_shelf_levels,
            left_wall_filler=req.left_wall_filler,
            right_wall_filler=req.right_wall_filler,
            room_name=req.room_name,
        )
        spec.overrides.wardrobe_upper_door_mode = req.wardrobe_upper_door_mode
        spec.overrides.plinth_height = float(req.wardrobe_plinth_height)
        compiled = compile_universal(spec, base_dir=BASE_DIR)
        fit_validation = _validate_spec_modules_fit(spec)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "spec": spec.model_dump(mode="json"),
        "audit_status": compiled.audit_report.status,
        "audit_items": [a.model_dump(mode="json") for a in compiled.audit_report.items],
        "validation": fit_validation,
        "elevations": compiled.summary_2d.elevations,
        "parts": [p.model_dump(mode="json") for p in compiled.parts],
        "total_parts": len(compiled.parts),
    }


@router.post("/wardrobe/flip")
def post_v6_wardrobe_flip(req: V6WardrobeSpecRequest) -> Dict[str, Any]:
    """Đảo vế Trái <-> Phải toàn bộ Tủ Áo và biên dịch lại 2D/3D."""
    try:
        flipped = flip_wardrobe_spec(req.spec)
        compiled = compile_universal(flipped, base_dir=BASE_DIR)
        fit_validation = _validate_spec_modules_fit(flipped)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "spec": flipped.model_dump(mode="json"),
        "audit_status": compiled.audit_report.status,
        "audit_items": [a.model_dump(mode="json") for a in compiled.audit_report.items],
        "validation": fit_validation,
        "elevations": compiled.summary_2d.elevations,
        "parts": [p.model_dump(mode="json") for p in compiled.parts],
        "total_parts": len(compiled.parts),
    }


@router.post("/wardrobe/compile")
def post_v6_wardrobe_compile(req: V6WardrobeSpecRequest) -> Dict[str, Any]:
    """Biên dịch trực tiếp spec Tủ Áo sau khi người dùng sửa trên bảng khoang -> trả parts thật."""
    try:
        spec = req.spec.model_copy(deep=True)
        if req.sync_upper and spec.cabinet_type == "wardrobe":
            _rebuild_wardrobe_upper_modules(spec)
        compiled = compile_universal(spec, base_dir=BASE_DIR)
        fit_validation = _validate_spec_modules_fit(spec)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "spec": spec.model_dump(mode="json"),
        "audit_status": compiled.audit_report.status,
        "audit_items": [a.model_dump(mode="json") for a in compiled.audit_report.items],
        "validation": fit_validation,
        "elevations": compiled.summary_2d.elevations,
        "parts": [p.model_dump(mode="json") for p in compiled.parts],
        "total_parts": len(compiled.parts),
    }


@router.post("/delete_module")
def post_v6_delete_module(req: V6DeleteModuleRequest) -> Dict[str, Any]:
    """Xóa khoang và gộp sang trái/phải hoặc bù đều các khoang mở khóa + kiểm định lại."""
    try:
        updated_spec, focus_id = delete_or_merge_module(
            spec=req.spec,
            module_id=req.module_id,
            mode=req.mode,
            locked_ids=req.locked_ids,
            brand=req.brand,
            base_dir=BASE_DIR,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    fit_validation = _validate_spec_modules_fit(updated_spec)
    compiled = compile_universal(updated_spec, base_dir=BASE_DIR)

    return {
        "spec": updated_spec.model_dump(mode="json"),
        "focus_module_id": focus_id,
        "audit_status": compiled.audit_report.status,
        "audit_items": [a.model_dump(mode="json") for a in compiled.audit_report.items],
        "validation": fit_validation,
        "elevations": compiled.summary_2d.elevations,
        "parts": [p.model_dump(mode="json") for p in compiled.parts],
        "total_parts": len(compiled.parts),
    }


@router.post("/move_module")
def post_v6_move_module(req: V6MoveModuleRequest) -> Dict[str, Any]:
    """Kéo thả khoang thông minh (cùng nhánh đổi chỗ; khác nhánh SEG_1 <-> SEG_2 chuyển hẳn + tự bù trừ)."""
    try:
        updated_spec, focus_id = move_module_in_spec(
            spec=req.spec,
            source_id=req.source_id,
            target_id=req.target_id,
            locked_ids=req.locked_ids,
            brand=req.brand,
            base_dir=BASE_DIR,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    fit_validation = _validate_spec_modules_fit(updated_spec)
    compiled = compile_universal(updated_spec, base_dir=BASE_DIR)

    return {
        "spec": updated_spec.model_dump(mode="json"),
        "focus_module_id": focus_id,
        "audit_status": compiled.audit_report.status,
        "audit_items": [a.model_dump(mode="json") for a in compiled.audit_report.items],
        "validation": fit_validation,
        "elevations": compiled.summary_2d.elevations,
        "parts": [p.model_dump(mode="json") for p in compiled.parts],
        "total_parts": len(compiled.parts),
    }


@router.post("/add_module")
def post_v6_add_module(req: V6AddModuleRequest) -> Dict[str, Any]:
    """Thêm 1 khoang mới cạnh khoang đang chọn + tự co khoang mở khóa trên nhánh cho vừa khít."""
    try:
        updated_spec, focus_id = add_module_in_spec(
            spec=req.spec,
            anchor_module_id=req.anchor_module_id,
            role=req.role,
            width=req.width,
            position=req.position,
            locked_ids=req.locked_ids,
            brand=req.brand,
            base_dir=BASE_DIR,
            oven_height=req.oven_height,
            pantry_depth=req.pantry_depth,
            pantry_door_style=req.pantry_door_style,
            pantry_interior=req.pantry_interior,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    fit_validation = _validate_spec_modules_fit(updated_spec)
    compiled = compile_universal(updated_spec, base_dir=BASE_DIR)

    return {
        "spec": updated_spec.model_dump(mode="json"),
        "focus_module_id": focus_id,
        "audit_status": compiled.audit_report.status,
        "audit_items": [a.model_dump(mode="json") for a in compiled.audit_report.items],
        "validation": fit_validation,
        "elevations": compiled.summary_2d.elevations,
        "parts": [p.model_dump(mode="json") for p in compiled.parts],
        "total_parts": len(compiled.parts),
    }


@router.post("/build_payload")
def post_v6_build_payload(req: V6BuildPayloadRequest) -> Dict[str, Any]:
    """Biên dịch tủ -> Cổng AABB -> Cổng ABF Pre-Flight -> ánh xạ màu RGB -> trả JSON payload sạch cho Ruby."""
    try:
        compiled = compile_universal(req.spec, base_dir=BASE_DIR)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
    if overlaps:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "AABB_OVERLAP_DETECTED",
                "message": f"Phát hiện {len(overlaps)} cặp tấm ván giao cắt 3D.",
                "overlaps": overlaps,
            },
        )

    payload = build_abf_export_payload(
        compiled=compiled,
        spec=req.spec,
        back_thickness_mm=req.back_thickness_mm,
    )
    abf_errors = validate_abf_payload(payload)
    if abf_errors:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "ABF_PREFLIGHT_FAILED",
                "message": f"Cổng kiểm định ABF phát hiện {len(abf_errors)} lỗi.",
                "abf_errors": abf_errors,
            },
        )

    color_map = _build_material_color_map(
        material_preset_id=req.material_preset_id,
        carcass_material_id=req.carcass_material_id,
        door_material_id=req.door_material_id,
    )
    color_map.setdefault("Thiet Bi Den", {"id": "thiet_bi_den", "name_vi": "Kính đen thiết bị", "rgb": [32, 36, 42], "alpha": 1.0})
    color_map.setdefault("Thiet Bi Tu Lanh", {"id": "thiet_bi_tu_lanh", "name_vi": "Thép xám tủ lạnh", "rgb": [155, 162, 170], "alpha": 1.0})
    color_map.setdefault("Den LED Gam Tu", {"id": "den_led_gam_tu", "name_vi": "Đèn LED ấm 3000K", "rgb": [255, 240, 196], "alpha": 1.0})
    payload["material_colors"] = color_map

    # Gắn trực tiếp color_rgb / color_alpha & chuẩn hóa tag '9. Phu kien' cho TV/Soundbar/Gương LED
    for part in payload.get("parts", []):
        role_u = str(part.get("role") or "").strip().upper()
        if role_u in {"TV", "SOUNDBAR", "LED_MIRROR"}:
            part["layer_tag"] = "9. Phu kien"
            part["is_board"] = False
            part["board_index"] = None
        mname = part.get("material_name")
        if mname in color_map:
            part["color_rgb"] = color_map[mname]["rgb"]
            part["color_alpha"] = color_map[mname]["alpha"]

    payload["audit_status"] = compiled.audit_report.status
    payload["aabb_overlaps"] = []
    payload["abf_errors"] = []
    payload["moc_v6_spec"] = req.spec.model_dump(mode="json")
    return payload


@router.post("/export_bom")
def post_v6_export_bom(req: V6ExportRequest) -> Dict[str, Any]:
    """Biên dịch tủ và xuất báo cáo BOM (CSV UTF-8-SIG + JSON)."""
    try:
        compiled = compile_universal(req.spec, base_dir=BASE_DIR)
        out_dir = _resolve_export_dir(req.spec, req.output_dir)
        return export_bom_report(compiled=compiled, spec=req.spec, out_dir=out_dir, base_dir=BASE_DIR)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/export_mep_2d")
def post_v6_export_mep_2d(req: V6ExportRequest) -> Dict[str, Any]:
    """Biên dịch tủ và xuất Tờ chốt mặt đứng 2D + Điểm chờ MEP (SVG + HTML sẵn in PDF)."""
    try:
        compiled = compile_universal(req.spec, base_dir=BASE_DIR)
        out_dir = _resolve_export_dir(req.spec, req.output_dir)
        return export_mep_2d_sheet(compiled=compiled, spec=req.spec, out_dir=out_dir)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/export_mep_cad")
def post_v6_export_mep_cad(req: V6ExportRequest) -> Dict[str, Any]:
    """Biên dịch tủ và xuất Tờ Bản Vẽ Bổ Điện Nước (MEP) riêng chuẩn CAD gửi thợ điện nước."""
    try:
        compiled = compile_universal(req.spec, base_dir=BASE_DIR)
        out_dir = _resolve_export_dir(req.spec, req.output_dir)
        return export_mep_cad_sheet(
            compiled=compiled,
            spec=req.spec,
            out_dir=out_dir,
            branch_filter=req.branch_filter or "all",
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/open_file")
def post_v6_open_file(req: V6OpenFileRequest) -> Dict[str, Any]:
    """Mở trực tiếp file bản vẽ (.html/.svg/.csv) đã xuất trong thư mục exports bằng ứng dụng mặc định."""
    import os
    target = Path(req.path).resolve()
    exports_root = (BASE_DIR / "memory" / "exports").resolve()
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tệp: {target}")
    if target.suffix.lower() not in {".html", ".svg", ".csv", ".json", ".pdf", ".png"}:
        raise HTTPException(status_code=400, detail="Định dạng tệp không được phép mở.")
    try:
        target.relative_to(exports_root)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Chỉ cho phép mở tệp nằm trong thư mục memory/exports.") from exc
    if hasattr(os, "startfile"):
        os.startfile(str(target))
    return {"status": "opened", "path": str(target)}


@router.get("/render/presets")
def get_v6_render_presets() -> Dict[str, Any]:
    """Trả danh sách Phong cách (4 preset) và Ánh sáng (3 preset) cho Tab 2 MỘC Render."""
    return {
        "style_presets": RENDER_STYLE_PRESETS,
        "lighting_presets": LIGHTING_PRESETS,
    }


@router.post("/render")
def post_v6_render(req: V6RenderRequest) -> Dict[str, Any]:
    """Nhận ảnh SketchUp Viewport Base64 (+ ảnh tham chiếu) -> gọi Gemini API hoặc Google Flow handoff."""
    try:
        return render_viewport(
            viewport_base64=req.viewport_base64,
            reference_base64=req.reference_base64,
            style_id=req.style_id,
            lighting_id=req.lighting_id,
            mode=req.mode,
            user_notes=req.user_notes,
            preserve_geometry=req.preserve_geometry,
            cabinet_summary=req.cabinet_summary,
            output_dir=req.output_dir,
            base_dir=BASE_DIR,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/parse_floorplan")
def post_v6_parse_floorplan(req: V6ParseFloorplanRequest) -> Dict[str, Any]:
    """Đọc mặt bằng 2D DXF/PDF từ Base64 -> trả tường chữ I, cặp góc chữ L hoặc ảnh PDF preview."""
    raw_b64 = req.file_base64.strip()
    if "," in raw_b64 and raw_b64.lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]
    try:
        file_bytes = base64.b64decode(raw_b64, validate=False)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Dữ liệu file_base64 không hợp lệ: {exc}") from exc

    try:
        return parse_floorplan_file(
            filename=req.filename,
            file_bytes=file_bytes,
            min_wall_mm=req.min_wall_mm,
            page_index=req.page_index,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/plan_from_text")
def post_v6_plan_from_text(req: V6PlanFromTextRequest) -> Dict[str, Any]:
    """Dịch câu lệnh tiếng Việt sang cấu hình Catalog v6, tùy chọn tự chia luôn 2 phương án PA1/PA2."""
    try:
        parsed = parse_vietnamese_command(
            prompt=req.prompt,
            use_ai=req.use_ai,
            base_dir=BASE_DIR,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    solve_result: Optional[Dict[str, Any]] = None
    if req.auto_solve:
        solve_req = V6SolveRequest(
            cabinet_type=parsed["cabinet_type"],
            total_width=float(parsed["width"]),
            depth=float(parsed["depth"]) if parsed.get("depth") else None,
            height=float(parsed["height"]),
            brand=str(parsed.get("brand") or "Eurogold"),
            required_features=parsed.get("features") or None,
            shape=parsed.get("shape") or "I_SHAPE",
            segment2_width=float(parsed["segment2_width"]) if parsed.get("segment2_width") else None,
            tv_code=parsed.get("tv_code"),
            include_soundbar=bool(parsed.get("include_soundbar", False)),
            basin_code=parsed.get("basin_code"),
            include_mirror=bool(parsed.get("include_mirror", True)),
        )
        solve_result = post_v6_solve(solve_req)

    return {
        "parsed": parsed,
        "solve_result": solve_result,
    }


@router.get("/corona_bridge")
def get_v6_corona_bridge() -> Dict[str, Any]:
    """Trả đường dẫn, nội dung script MaxScript Corona 9 Remapper và bảng ánh xạ vật liệu xưởng."""
    script_path = BASE_DIR / "bridges" / "corona9_material_remapper.ms"
    if not script_path.is_file():
        raise HTTPException(status_code=404, detail=f"Không tìm thấy script cầu nối Corona 9: {script_path}")

    bundle = load_catalogs(base_dir=BASE_DIR)
    mappings = [
        {
            "id": m.id,
            "name_vi": m.name_vi,
            "material_group": m.material_group,
            "abf_material_name": m.abf_material_name,
            "rgb": list(m.rgb),
            "alpha": float(m.alpha),
            "corona_preset_name": m.corona_preset_name,
        }
        for m in bundle.materials
    ]

    return {
        "script_path": str(script_path),
        "relative_path": "bridges/corona9_material_remapper.ms",
        "script_content": script_path.read_text(encoding="utf-8"),
        "material_mappings": mappings,
    }
