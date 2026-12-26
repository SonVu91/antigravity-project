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

from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from agents.auto_solver import rebalance_on_width_edit, solve_layout
from agents.bom_mep_exporter import export_bom_report, export_mep_2d_sheet
from agents.catalog_loader import get_item_by_code, get_material_by_id, load_catalogs, validate_item_fit
from agents.schemas import CabinetSpec, ModuleSpec
from agents.skp_exporter import (
    DEFAULT_EXPORTS_DIR,
    build_abf_export_payload,
    sanitize_ascii_filename,
    validate_abf_payload,
)
from agents.universal_engine import check_aabb_overlaps, compile_universal

BASE_DIR = Path(__file__).resolve().parent.parent

router = APIRouter(prefix="/v6", tags=["moc-v6"])


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------

class V6SolveRequest(BaseModel):
    cabinet_type: str = Field(..., description="'kitchen' hoặc 'wardrobe'")
    total_width: float = Field(..., gt=0.0)
    depth: Optional[float] = Field(default=None, gt=0.0)
    height: float = Field(default=2700.0, gt=0.0)
    brand: str = Field(default="Eurogold")
    required_features: Optional[List[str]] = None
    locked_widths: Optional[Dict[str, float]] = None
    custom_items: Optional[Dict[str, str]] = None


class V6RebalanceRequest(BaseModel):
    spec: CabinetSpec
    module_id: str
    new_width: float = Field(..., gt=0.0)
    locked_ids: Optional[List[str]] = None
    brand: str = Field(default="Eurogold")


class V6BuildPayloadRequest(BaseModel):
    spec: CabinetSpec
    material_preset_id: Optional[str] = None
    carcass_material_id: Optional[str] = None
    door_material_id: Optional[str] = None
    back_thickness_mm: float = Field(default=8.0, gt=0.0)


class V6ExportRequest(BaseModel):
    spec: CabinetSpec
    output_dir: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _validate_spec_modules_fit(spec: CabinetSpec) -> Dict[str, Any]:
    """Chạy `validate_item_fit` trên từng khoang có `hardware_code` và tổng hợp trạng thái."""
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
                if cat_item.mount_type in ("FLOOR_CAVITY", "WALL_MOUNT"):
                    inner_w = float(mod.width)
                else:
                    inner_w = float(mod.width) - 2.0 * board_t

                depth = float(seg0.upper_depth if mod.tier == "UPPER" else seg0.base_depth)
                inner_d = depth if cat_item.mount_type == "FLOOR_CAVITY" else max(0.0, depth - board_t - 2.0 - back_recess)

                if spec.cabinet_type == "kitchen":
                    if mod.tier == "UPPER":
                        inner_h = max(0.0, total_h - 50.0 - (counter_h + 620.0) - 2.0 * board_t)
                    elif cat_item.mount_type == "FLOOR_CAVITY":
                        inner_h = counter_h - 20.0
                    else:
                        inner_h = max(0.0, (counter_h - 20.0) - 100.0 - 2.0 * board_t)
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
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    enriched_plans: Dict[str, Any] = {}
    for variant, spec in plans.items():
        compiled = compile_universal(spec, base_dir=BASE_DIR)
        fit_validation = _validate_spec_modules_fit(spec)
        enriched_plans[variant] = {
            "variant": variant,
            "spec": spec.model_dump(mode="json"),
            "audit_status": compiled.audit_report.status,
            "audit_items": [a.model_dump(mode="json") for a in compiled.audit_report.items],
            "validation": fit_validation,
            "elevations": compiled.summary_2d.elevations,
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
    payload["material_colors"] = color_map

    # Gắn trực tiếp color_rgb / color_alpha lên từng part để Ruby dùng ngay
    for part in payload.get("parts", []):
        mname = part.get("material_name")
        if mname in color_map:
            part["color_rgb"] = color_map[mname]["rgb"]
            part["color_alpha"] = color_map[mname]["alpha"]

    payload["audit_status"] = compiled.audit_report.status
    payload["aabb_overlaps"] = []
    payload["abf_errors"] = []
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
