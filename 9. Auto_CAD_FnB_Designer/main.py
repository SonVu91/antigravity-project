"""FastAPI local server & Web UI for 9. Auto_CAD_FnB_Designer."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from core.autocad_bridge import convert_dwg_to_dxf, find_accoreconsole, open_in_autocad
from core.brand_manager import create_derived_brand_profile, list_brands, load_brand_standards
from core.collision_gate import validate_layout
from core.dxf_exporter import export_layout_plan_dxf
from core.floorplan_inspector import create_floorplan_template_dxf, inspect_architect_floorplan
from core.reference_auditor import (
    audit_layout_against_references,
    promote_project_to_reference,
)
from core.schemas import (
    BrandStandards,
    CombinedZonePosition,
    CounterFacing,
    DishwashType,
    FloorMode,
    FrontDoorType,
    KitchenCounterMode,
    LayoutPlan,
    PlacedBlock,
    SeatingStyle,
    SiteIR,
    TriStateOption,
)
from core.site_parser import (
    create_site_template_dxf,
    inspect_site_upload,
    parse_site_json,
    rotate_site_frontage,
)
from core.space_planner import generate_layout_options
from core.tech_drawing_generator import generate_technical_drawings

ROOT = Path(__file__).resolve().parent
BRANDS_ROOT = ROOT / "brands"
IS_VERCEL = os.environ.get("VERCEL") == "1"
IS_CLOUD_ENV = IS_VERCEL or os.environ.get("CLOUD_MODE") == "1"

if IS_VERCEL:
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")
    SESSIONS_ROOT = Path("/tmp/auto_cad_fnb_sessions").resolve()
else:
    _default_sessions = (ROOT / "output" / "sessions").resolve()
    try:
        _default_sessions.mkdir(parents=True, exist_ok=True)
        SESSIONS_ROOT = _default_sessions
    except OSError:
        os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")
        SESSIONS_ROOT = Path("/tmp/auto_cad_fnb_sessions").resolve()

SESSIONS_ROOT.mkdir(parents=True, exist_ok=True)
CUSTOM_BRANDS_ROOT = (SESSIONS_ROOT / "_custom_brands").resolve()
_SAFE_SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _list_all_brands():
    merged = {b.brand_id: b for b in list_brands(BRANDS_ROOT)}
    if CUSTOM_BRANDS_ROOT.is_dir():
        for b in list_brands(CUSTOM_BRANDS_ROOT):
            merged.setdefault(b.brand_id, b)
    return sorted(merged.values(), key=lambda b: b.brand_id)


def _load_brand_any(brand_id: str):
    try:
        return load_brand_standards(BRANDS_ROOT, brand_id)
    except FileNotFoundError:
        p_file = CUSTOM_BRANDS_ROOT / brand_id / "brand_profile.json"
        if p_file.is_file():
            from core.schemas import BrandProfile

            profile = BrandProfile.model_validate_json(p_file.read_text(encoding="utf-8"))
            base_id = profile.base_brand_id or "pho_ly_quoc_su"
            base_std, master_blocks, ref_dir = load_brand_standards(BRANDS_ROOT, base_id)
            return base_std.apply_profile(profile), master_blocks, ref_dir
        raise


def _create_brand_safe(
    brand_id: str,
    brand_name: str,
    base_brand_id: str = "pho_ly_quoc_su",
    file_prefix: Optional[str] = None,
    project_subtitle: str = "THIẾT KẾ NỘI THẤT NHÀ HÀNG PHỞ",
) -> Path:
    target_root = CUSTOM_BRANDS_ROOT if IS_VERCEL else BRANDS_ROOT
    try:
        return create_derived_brand_profile(
            brands_root=target_root,
            brand_id=brand_id,
            brand_name=brand_name,
            base_brand_id=base_brand_id,
            file_prefix=file_prefix,
            project_subtitle=project_subtitle,
        )
    except OSError:
        CUSTOM_BRANDS_ROOT.mkdir(parents=True, exist_ok=True)
        return create_derived_brand_profile(
            brands_root=CUSTOM_BRANDS_ROOT,
            brand_id=brand_id,
            brand_name=brand_name,
            base_brand_id=base_brand_id,
            file_prefix=file_prefix,
            project_subtitle=project_subtitle,
        )


def _cleanup_old_sessions(max_age_hours: float = 24.0, keep_latest: int = 20) -> int:
    """Delete session directories older than max_age_hours while keeping keep_latest newest."""
    if not SESSIONS_ROOT.is_dir():
        return 0
    cutoff = time.time() - max_age_hours * 3600.0
    entries: List[Tuple[float, Path]] = []
    try:
        for child in SESSIONS_ROOT.iterdir():
            if child.is_dir():
                try:
                    entries.append((child.stat().st_mtime, child))
                except OSError:
                    continue
    except OSError:
        return 0

    entries.sort(key=lambda item: item[0], reverse=True)
    removed = 0
    for mtime, path in entries[max(0, keep_latest):]:
        if mtime < cutoff:
            try:
                shutil.rmtree(path, ignore_errors=False)
                removed += 1
            except OSError:
                continue
    return removed


_cleanup_old_sessions()


def _slugify_brand_id(raw_name: str) -> str:
    norm = unicodedata.normalize("NFD", raw_name.strip())
    norm = "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")
    norm = norm.replace("đ", "d").replace("Đ", "D").lower()
    return re.sub(r"[^a-z0-9]+", "_", norm).strip("_")


def _count_brand_references(brand_dir: Path) -> int:
    raw_dir = brand_dir / "raw_dxf"
    if raw_dir.is_dir():
        cnt = sum(1 for p in raw_dir.glob("*.dxf") if p.is_file())
        if cnt > 0:
            return cnt
    ext_dir = brand_dir / "extracted"
    if ext_dir.is_dir():
        return sum(
            1 for p in ext_dir.glob("*.json")
            if p.is_file() and not p.name.startswith("stage0_")
        )
    return 0


def _safe_session_file(session_id: str, filename: str) -> Path:
    """Resolve a session file safely inside SESSIONS_ROOT, blocking path traversal."""
    if not _SAFE_SESSION_RE.match(session_id or ""):
        raise HTTPException(status_code=400, detail="Invalid session_id")
    safe_name = Path(filename).name
    if not safe_name or safe_name in (".", ".."):
        raise HTTPException(status_code=400, detail="Invalid filename")
    target = (SESSIONS_ROOT / session_id / safe_name).resolve()
    try:
        target.relative_to(SESSIONS_ROOT)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid file path")
    return target


def _summarize_site(site) -> Dict[str, int]:
    doors = sum(1 for op in site.openings if op.kind in ("MAIN_DOOR", "BACK_DOOR"))
    windows = sum(1 for op in site.openings if op.kind == "WINDOW")
    return {
        "doors": doors,
        "windows": windows,
        "obstacles": len(site.obstacles),
        "mep_points": len(site.existing_mep),
    }


_DEFAULT_EDITOR_PALETTE = (
    ("TABLE_4", "Bàn 4 (4 ghế)", 1200.0, 1487.0, 4, "DINING", 90.0),
    ("TABLE_2", "Bàn 2 (2 ghế)", 1487.0, 700.0, 2, "DINING", 0.0),
    ("TABLE_6", "Bàn 6 (6 ghế)", 1800.0, 1487.0, 6, "DINING", 90.0),
    ("CASHIER", "Bàn Thu Ngân", 900.0, 700.0, 0, "COUNTER", 0.0),
    ("DRINK_FRIDGE", "Tủ Mát Bán Nước", 700.0, 650.0, 0, "DINING_SERVICE", 0.0),
    ("THAN_TAI", "Bàn Thần Tài", 500.0, 500.0, 0, "FRONT_DECOR", 0.0),
    ("GAS_STOVE", "Bếp ga CN", 1200.0, 700.0, 0, "KITCHEN", 0.0),
    ("BONE_POT", "Nồi Xương", 750.0, 750.0, 0, "KITCHEN", 0.0),
    ("RICE_COOKER", "Tủ cơm", 1400.0, 700.0, 0, "KITCHEN", 0.0),
    ("CHOPPING_TABLE", "Bàn chặt", 1200.0, 600.0, 0, "KITCHEN", 0.0),
    ("PREP_TABLE", "Bàn sơ chế", 1500.0, 600.0, 0, "KITCHEN", 0.0),
    ("DISH_RACK", "Kệ bát", 1200.0, 600.0, 0, "KITCHEN", 0.0),
    ("FREEZER", "Tủ đông", 1200.0, 650.0, 0, "KITCHEN", 0.0),
    ("FRIDGE_KITCHEN", "Tủ mát bếp", 650.0, 650.0, 0, "KITCHEN", 0.0),
)


def _build_editor_palette(standards: BrandStandards) -> List[dict]:
    """Return the 6 standard equipment templates for the 2D interactive editor palette."""
    catalog = standards.blocks_catalog or {}
    palette: List[dict] = []
    for role, label, def_w, def_d, seats, zone, rot_deg in _DEFAULT_EDITOR_PALETTE:
        spec = catalog.get(role)
        use_catalog = spec is not None and spec.w_mm > 0 and spec.d_mm > 0
        block_name = (
            spec.block_name
            if (spec is not None and (spec.block_name or "").strip())
            else role
        )
        w_mm = round(float(spec.w_mm), 1) if use_catalog else def_w
        d_mm = round(float(spec.d_mm), 1) if use_catalog else def_d
        palette.append(
            {
                "role": role,
                "label": label,
                "block_name": block_name,
                "w_mm": w_mm,
                "d_mm": d_mm,
                "seats": seats,
                "zone": zone,
                "rotation_deg": rot_deg,
            }
        )
    return palette


app = FastAPI(title="Auto CAD FnB Designer", version="2.0.0")


class CreateBrandRequest(BaseModel):
    brand_id: str = ""
    brand_name: str
    base_brand_id: str = "pho_ly_quoc_su"
    file_prefix: Optional[str] = None
    project_subtitle: str = "THIẾT KẾ NỘI THẤT NHÀ HÀNG PHỞ"


class UpdatePlanRequest(BaseModel):
    session_id: str
    plan_id: str
    placed_blocks: List[PlacedBlock]


@app.get("/", response_class=HTMLResponse)
def serve_ui() -> HTMLResponse:
    ui_file = ROOT / "ui" / "index.html"
    if not ui_file.is_file():
        return HTMLResponse("<h1>UI not found</h1>", status_code=404)
    return HTMLResponse(ui_file.read_text(encoding="utf-8"))


@app.get("/api/health")
def api_health():
    return {
        "status": "ok",
        "version": "2.0.0",
        "cloud_mode": IS_CLOUD_ENV or (sys.platform != "win32"),
        "autocad_console_available": find_accoreconsole() is not None,
        "cad_open_available": (sys.platform == "win32" and not IS_CLOUD_ENV),
    }


@app.get("/api/brands")
def api_list_brands():
    brands = _list_all_brands()
    ref_counts: Dict[str, int] = {}
    for b in brands:
        base_id = b.base_brand_id or b.brand_id
        ref_counts[b.brand_id] = _count_brand_references(BRANDS_ROOT / base_id)
    return {
        "brands": [b.model_dump() for b in brands],
        "reference_counts": ref_counts,
    }


@app.post("/api/brands")
def api_create_brand(req: CreateBrandRequest):
    name = (req.brand_name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Vui lòng nhập tên thương hiệu.")
    slug = _slugify_brand_id(req.brand_id or name)
    if not slug:
        raise HTTPException(status_code=400, detail="Mã thương hiệu không hợp lệ.")
    prefix = (req.file_prefix or "").strip().upper() or None
    path = _create_brand_safe(
        brand_id=slug,
        brand_name=name,
        base_brand_id=req.base_brand_id,
        file_prefix=prefix,
        project_subtitle=req.project_subtitle,
    )
    return {
        "status": "ok",
        "brand_id": slug,
        "profile_path": str(path),
        "brands": [b.model_dump() for b in _list_all_brands()],
    }


@app.get("/api/site-template")
def api_download_site_template():
    tpl = BRANDS_ROOT / "shared" / "site_template.dxf"
    if not tpl.is_file():
        try:
            create_site_template_dxf(tpl)
        except OSError:
            tpl = SESSIONS_ROOT / "site_template.dxf"
            if not tpl.is_file():
                create_site_template_dxf(tpl)
    return FileResponse(path=str(tpl), filename="site_template.dxf")


@app.post("/api/inspect-site")
async def api_inspect_site(
    site_file: UploadFile = File(...),
    room_id: Optional[str] = Form(None),
    frontage_rotation_deg: int = Form(0),
    floor_mode: FloorMode = Form("GROUND_FULL"),
    kitchen_counter_mode: KitchenCounterMode = Form("AUTO"),
):
    """Parse an uploaded site survey file immediately and return 2D preview geometry + room list."""
    if not site_file.filename:
        raise HTTPException(status_code=400, detail="Chưa chọn file hiện trạng.")
    raw_bytes = await site_file.read()
    try:
        res = inspect_site_upload(
            filename=site_file.filename,
            raw_bytes=raw_bytes,
            floor_mode=floor_mode,
            kitchen_counter_mode=kitchen_counter_mode,
            room_id=room_id or None,
            frontage_rotation_deg=frontage_rotation_deg,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không thể phân tích file '{site_file.filename}': {exc}")

    return {
        "filename": site_file.filename,
        "source_format": res.source_format,
        "site": res.site.model_dump(),
        "rooms": [
            {"room_id": r.room_id, "name": r.name, "area_m2": r.area_m2}
            for r in res.rooms
        ],
        "selected_room_id": res.selected_room_id,
        "warnings": res.warnings,
        "summary": _summarize_site(res.site),
    }


@app.post("/api/plan")
async def api_generate_plans(
    brand_id: str = Form("pho_ly_quoc_su"),
    custom_brand_name: Optional[str] = Form(None),
    project_name: str = Form("du_an_moi"),
    floor_mode: FloorMode = Form("GROUND_FULL"),
    kitchen_counter_mode: KitchenCounterMode = Form("AUTO"),
    combined_zone_position: CombinedZonePosition = Form("FRONT"),
    counter_facing: CounterFacing = Form("AUTO"),
    seating_style: SeatingStyle = Form("AUTO"),
    include_than_tai: bool = Form(True),
    include_drink_fridge: bool = Form(True),
    include_rice_cooker: TriStateOption = Form("AUTO"),
    include_prep_island: TriStateOption = Form("AUTO"),
    front_door_type: FrontDoorType = Form("SLIDING"),
    dishwash_type: DishwashType = Form("AUTO"),
    ceiling_height_mm: float = Form(3100.0),
    width_mm: Optional[float] = Form(None),
    depth_mm: Optional[float] = Form(None),
    room_id: Optional[str] = Form(None),
    frontage_rotation_deg: int = Form(0),
    site_file: Optional[UploadFile] = File(None),
):
    resolved_brand_id = (brand_id or "").strip() or "pho_ly_quoc_su"
    if custom_brand_name and custom_brand_name.strip():
        raw_name = custom_brand_name.strip()
        existing = {b.brand_name.lower(): b.brand_id for b in _list_all_brands()}
        if raw_name.lower() in existing:
            resolved_brand_id = existing[raw_name.lower()]
        else:
            slug = _slugify_brand_id(raw_name) or "thuong_hieu_moi"
            if not (BRANDS_ROOT / slug / "brand_profile.json").is_file() and not (BRANDS_ROOT / slug / "brand_standards.json").is_file():
                _create_brand_safe(
                    brand_id=slug,
                    brand_name=raw_name,
                    base_brand_id="pho_ly_quoc_su",
                )
            resolved_brand_id = slug

    try:
        standards, master_blocks, ref_dir = _load_brand_any(resolved_brand_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    _cleanup_old_sessions()
    session_id = uuid.uuid4().hex[:10]
    session_dir = SESSIONS_ROOT / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    source_format = "Nhập nhanh W × D"
    site_warnings = []
    rooms_meta = []
    selected_room_id = None

    if site_file is not None and site_file.filename:
        raw_bytes = await site_file.read()
        try:
            inspect_res = inspect_site_upload(
                filename=site_file.filename,
                raw_bytes=raw_bytes,
                site_id=project_name,
                floor_mode=floor_mode,
                kitchen_counter_mode=kitchen_counter_mode,
                room_id=room_id or None,
                frontage_rotation_deg=frontage_rotation_deg,
                work_dir=session_dir,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Không thể đọc bản vẽ hiện trạng '{site_file.filename}': {exc}",
            )
        site = inspect_res.site
        source_format = inspect_res.source_format
        site_warnings = inspect_res.warnings
        rooms_meta = [
            {"room_id": r.room_id, "name": r.name, "area_m2": r.area_m2}
            for r in inspect_res.rooms
        ]
        selected_room_id = inspect_res.selected_room_id
    else:
        w = float(width_mm) if width_mm is not None else 6000.0
        d = float(depth_mm) if depth_mm is not None else 13000.0
        if w < 2000.0 or w > 50000.0 or d < 3000.0 or d > 80000.0:
            raise HTTPException(
                status_code=400,
                detail="Kích thước mặt bằng không hợp lệ (Mặt tiền W: 2.000–50.000 mm, Chiều sâu D: 3.000–80.000 mm).",
            )
        site = parse_site_json(
            {"site_id": project_name, "width_mm": w, "depth_mm": d},
            floor_mode=floor_mode,
            kitchen_counter_mode=kitchen_counter_mode,
        )
        if int(frontage_rotation_deg) % 360 != 0:
            site = rotate_site_frontage(site, int(frontage_rotation_deg))

    site = site.model_copy(
        update={
            "combined_zone_position": combined_zone_position,
            "counter_facing": counter_facing,
            "seating_style": seating_style,
            "include_than_tai": include_than_tai,
            "include_drink_fridge": include_drink_fridge,
            "include_rice_cooker": include_rice_cooker,
            "include_prep_island": include_prep_island,
            "front_door_type": front_door_type,
            "dishwash_type": dishwash_type,
            "ceiling_height_mm": max(2600.0, min(4500.0, float(ceiling_height_mm or 3100.0))),
        }
    )

    try:
        plans = generate_layout_options(site, standards)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Lỗi khi tính toán bố trí mặt bằng: {exc}")

    plan_payloads = []
    for plan in plans:
        out_name = f"{standards.brand_overrides.file_prefix}_{plan.plan_id}.dxf"
        out_dxf = session_dir / out_name
        export_layout_plan_dxf(
            site=site,
            plan=plan,
            standards=standards,
            output_dxf=out_dxf,
            master_blocks_dxf=master_blocks if master_blocks.is_file() else None,
        )
        scorecard = audit_layout_against_references(site, plan, ref_dir)
        plan_payloads.append(
            {
                "plan": plan.model_dump(),
                "scorecard": scorecard.model_dump(),
                "dxf_filename": out_name,
                "download_url": f"/api/download/{session_id}/{out_name}",
            }
        )

    session_meta = {
        "brand_id": resolved_brand_id,
        "site": site.model_dump(),
        "plans": {p.plan_id: p.model_dump() for p in plans},
    }
    (session_dir / "session_meta.json").write_text(
        json.dumps(session_meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return {
        "session_id": session_id,
        "source_format": source_format,
        "warnings": site_warnings,
        "rooms": rooms_meta,
        "selected_room_id": selected_room_id,
        "brand": standards.brand_overrides.model_dump(),
        "site": site.model_dump(),
        "summary": _summarize_site(site),
        "plans": plan_payloads,
        "palette": _build_editor_palette(standards),
    }


@app.post("/api/plan/update")
def api_update_plan(req: UpdatePlanRequest):
    meta_path = _safe_session_file(req.session_id, "session_meta.json")
    if not meta_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy session_meta.json cho phiên làm việc này.",
        )

    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không thể đọc session_meta.json: {exc}")

    plans_map = meta.get("plans") or {}
    if req.plan_id not in plans_map:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy phương án '{req.plan_id}' trong phiên làm việc.",
        )

    site = SiteIR.model_validate(meta["site"])
    brand_id = meta.get("brand_id") or "pho_ly_quoc_su"
    try:
        standards, master_blocks, ref_dir = _load_brand_any(brand_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    base_plan = LayoutPlan.model_validate(plans_map[req.plan_id])
    total_seats = sum(max(0, int(b.seats)) for b in req.placed_blocks)
    table_counts: Dict[str, int] = {}
    for b in req.placed_blocks:
        if b.role.startswith("TABLE_"):
            table_counts[b.role] = table_counts.get(b.role, 0) + 1

    updated_plan = base_plan.model_copy(
        update={
            "placed_blocks": req.placed_blocks,
            "total_seats": total_seats,
            "table_counts": table_counts,
        }
    )

    report = validate_layout(
        site,
        updated_plan,
        min_aisle_mm=standards.ergonomics.main_aisle_min_mm,
    )
    updated_plan = updated_plan.model_copy(update={"collision_free": report.passed})

    session_dir = meta_path.parent
    out_name = f"{standards.brand_overrides.file_prefix}_{updated_plan.plan_id}.dxf"
    out_dxf = session_dir / out_name
    export_layout_plan_dxf(
        site=site,
        plan=updated_plan,
        standards=standards,
        output_dxf=out_dxf,
        master_blocks_dxf=master_blocks if master_blocks.is_file() else None,
    )

    scorecard = audit_layout_against_references(site, updated_plan, ref_dir)

    plans_map[req.plan_id] = updated_plan.model_dump()
    meta["plans"] = plans_map
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "session_id": req.session_id,
        "plan": updated_plan.model_dump(),
        "collision_report": {
            "passed": report.passed,
            "out_of_bounds_indices": report.out_of_bounds_indices,
            "overlapping_pairs": [list(p) for p in report.overlapping_pairs],
            "obstacle_collisions": report.obstacle_collisions,
            "aisle_connected": report.aisle_connected,
            "min_aisle_mm": report.min_aisle_mm,
        },
        "scorecard": scorecard.model_dump(),
        "dxf_filename": out_name,
        "download_url": f"/api/download/{req.session_id}/{out_name}",
    }


@app.get("/api/template-floorplan")
def api_download_floorplan_template(brand_id: str = "pho_ly_quoc_su"):
    """Download ready-to-use TEMPLATE_MAT_BANG_<PREFIX>.dxf containing all Atomic Equipment Blocks."""
    try:
        standards, master_blocks, _ = _load_brand_any(brand_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    prefix = standards.brand_overrides.file_prefix
    tpl_path = SESSIONS_ROOT / f"TEMPLATE_MAT_BANG_{prefix}.dxf"
    create_floorplan_template_dxf(
        tpl_path,
        standards=standards,
        master_blocks_dxf=master_blocks if master_blocks.is_file() else None,
    )
    return FileResponse(path=str(tpl_path), filename=tpl_path.name)


@app.post("/api/inspect-floorplan")
async def api_inspect_architect_floorplan(
    brand_id: str = Form("pho_ly_quoc_su"),
    floorplan_file: UploadFile = File(...),
):
    """Inspect architect-drawn .dwg/.dxf floorplan -> return detected equipment, measured fabrication dims & preview PNG."""
    if not floorplan_file.filename:
        raise HTTPException(status_code=400, detail="Vui lòng chọn file mặt bằng .dwg hoặc .dxf.")
    raw_bytes = await floorplan_file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="File mặt bằng tải lên bị rỗng.")
    try:
        standards, _, _ = _load_brand_any(brand_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    _cleanup_old_sessions()
    sid = uuid.uuid4().hex[:10]
    session_dir = SESSIONS_ROOT / sid
    session_dir.mkdir(parents=True, exist_ok=True)

    try:
        res = inspect_architect_floorplan(
            filename=floorplan_file.filename,
            raw_bytes=raw_bytes,
            standards=standards,
            work_dir=session_dir,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Không thể đọc file mặt bằng '{floorplan_file.filename}': {exc}",
        )

    preview_url = (
        f"/api/download/{sid}/{res.preview_png_path.name}"
        if res.preview_png_path and res.preview_png_path.is_file()
        else None
    )
    return {
        "session_id": sid,
        "dxf_filename": res.dxf_path.name,
        "source_format": res.source_format,
        "preview_png_url": preview_url,
        "role_counts": res.role_counts,
        "total_seats": res.total_seats,
        "measured_params": res.measured_params,
        "site_bbox_mm": res.site_bbox_mm,
        "detection_breakdown": res.detection_breakdown,
        "warnings": res.warnings,
    }


@app.post("/api/deploy")
async def api_deploy_technical_drawings(
    brand_id: str = Form("pho_ly_quoc_su"),
    project_name: str = Form("du_an_moi"),
    designer_name: str = Form("KTS. NGUYỄN VŨ SƠN"),
    issue_date: Optional[str] = Form(None),
    ceiling_height_mm: float = Form(3100.0),
    preserve_original_base: bool = Form(False),
    counter_len_mm: Optional[float] = Form(None),
    counter_depth_mm: Optional[float] = Form(None),
    side_len_mm: Optional[float] = Form(None),
    kitchen_door_w_mm: Optional[float] = Form(None),
    chopping_w_mm: Optional[float] = Form(None),
    chopping_d_mm: Optional[float] = Form(None),
    dish_rack_w_mm: Optional[float] = Form(None),
    dish_rack_d_mm: Optional[float] = Form(None),
    cashier_w_mm: Optional[float] = Form(None),
    cashier_d_mm: Optional[float] = Form(None),
    session_id: Optional[str] = Form(None),
    dxf_filename: Optional[str] = Form(None),
    approved_file: Optional[UploadFile] = File(None),
):
    try:
        standards, master_blocks, ref_dir = _load_brand_any(brand_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    if session_id is not None and session_id != "":
        if not _SAFE_SESSION_RE.match(session_id):
            raise HTTPException(status_code=400, detail="Invalid session_id")
        sid = session_id
    else:
        sid = uuid.uuid4().hex[:10]
    session_dir = (SESSIONS_ROOT / sid).resolve()
    try:
        session_dir.relative_to(SESSIONS_ROOT)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid session_id")
    session_dir.mkdir(parents=True, exist_ok=True)

    if approved_file is not None and approved_file.filename:
        ext = Path(approved_file.filename).suffix.lower()
        if ext not in (".dxf", ".dwg"):
            raise HTTPException(status_code=400, detail="File mặt bằng đã chốt phải có định dạng .dxf hoặc .dwg.")
        raw_bytes = await approved_file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="File mặt bằng tải lên bị rỗng.")
        if ext == ".dwg":
            tmp_dwg = session_dir / "layout_chot_uploaded.dwg"
            tmp_dwg.write_bytes(raw_bytes)
            approved_path = session_dir / "layout_chot_uploaded.dxf"
            convert_dwg_to_dxf(tmp_dwg, approved_path)
        else:
            approved_path = session_dir / "layout_chot_uploaded.dxf"
            approved_path.write_bytes(raw_bytes)
    elif session_id and dxf_filename:
        approved_path = _safe_session_file(session_id, dxf_filename)
        if not approved_path.is_file():
            raise HTTPException(status_code=404, detail="Không tìm thấy file DXF của phương án trong phiên làm việc.")
    else:
        raise HTTPException(status_code=400, detail="Vui lòng chọn phương án hoặc tải lên file mặt bằng .dwg / .dxf.")

    overrides_map: Dict[str, float] = {}
    for k, v in [
        ("counter_len_mm", counter_len_mm),
        ("counter_depth_mm", counter_depth_mm),
        ("side_len_mm", side_len_mm),
        ("kitchen_door_w_mm", kitchen_door_w_mm),
        ("ceiling_height_mm", ceiling_height_mm),
        ("chopping_w_mm", chopping_w_mm),
        ("chopping_d_mm", chopping_d_mm),
        ("dish_rack_w_mm", dish_rack_w_mm),
        ("dish_rack_d_mm", dish_rack_d_mm),
        ("cashier_w_mm", cashier_w_mm),
        ("cashier_d_mm", cashier_d_mm),
    ]:
        if v is not None and v > 0:
            overrides_map[k] = float(v)

    try:
        result, scorecard = generate_technical_drawings(
            approved_layout_dxf=approved_path,
            standards=standards,
            output_dir=session_dir,
            project_name=project_name,
            master_blocks_dxf=master_blocks if master_blocks.is_file() else None,
            reference_brand_dir=ref_dir,
            designer_name=(designer_name or "KTS. NGUYỄN VŨ SƠN").strip(),
            issue_date=(issue_date or "").strip() or None,
            ceiling_height_mm=max(2600.0, min(4500.0, float(ceiling_height_mm or 3100.0))),
            preserve_original_base=preserve_original_base,
            overrides=overrides_map,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không thể triển khai bản vẽ kỹ thuật từ file DXF này: {exc}")

    dxf_name = Path(result.output_dxf_path).name
    boq_name = Path(result.boq_xlsx_path).name
    pdf_name = f"{Path(result.output_dxf_path).stem}.pdf"
    pdf_path = session_dir / pdf_name
    preview_name = f"{Path(result.output_dxf_path).stem}_preview.png"
    preview_path = session_dir / preview_name
    return {
        "session_id": sid,
        "result": result.model_dump(),
        "scorecard": scorecard.model_dump(),
        "dxf_download_url": f"/api/download/{sid}/{dxf_name}",
        "boq_download_url": f"/api/download/{sid}/{boq_name}",
        "pdf_download_url": f"/api/download/{sid}/{pdf_name}" if pdf_path.is_file() else None,
        "preview_png_url": f"/api/download/{sid}/{preview_name}" if preview_path.is_file() else None,
    }


@app.post("/api/promote-reference")
async def api_promote_reference(
    brand_id: str = Form("pho_ly_quoc_su"),
    project_name: str = Form("du_an_chot"),
    finalized_file: UploadFile = File(...),
):
    if IS_VERCEL:
        raise HTTPException(
            status_code=400,
            detail="Tính năng lưu công trình vào kho mẫu vĩnh viễn chỉ khả dụng khi chạy bản Local trên máy tính (Cloud Web App chạy ở chế độ chỉ đọc).",
        )
    if not finalized_file.filename or not finalized_file.filename.lower().endswith(".dxf"):
        raise HTTPException(status_code=400, detail="File lưu vào kho mẫu phải có định dạng .dxf.")
    raw_bytes = await finalized_file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="File tải lên bị rỗng.")
    try:
        _, _, ref_dir = _load_brand_any(brand_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    tmp_path = SESSIONS_ROOT / f"promote_{uuid.uuid4().hex[:8]}.dxf"
    tmp_path.write_bytes(raw_bytes)
    try:
        archived = promote_project_to_reference(tmp_path, ref_dir, project_name=project_name)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không thể lưu công trình vào kho mẫu: {exc}")
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return {
        "status": "ok",
        "archived_path": str(archived),
        "reference_count": _count_brand_references(ref_dir),
    }


@app.post("/api/open-autocad")
def api_open_in_autocad(session_id: str = Form(...), filename: str = Form(...)):
    target = _safe_session_file(session_id, filename)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy file để mở trên AutoCAD.")
    try:
        mode = open_in_autocad(target)
        return {"status": "ok", "mode": mode, "opened": str(target)}
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Không mở được file trên AutoCAD ({exc}). Bạn vẫn có thể bấm 'Tải .dxf' để mở thủ công.",
        )


@app.get("/api/download/{session_id}/{filename}")
def api_download(session_id: str, filename: str):
    target = _safe_session_file(session_id, filename)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path=str(target), filename=target.name)
