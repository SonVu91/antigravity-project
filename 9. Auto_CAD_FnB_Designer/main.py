"""FastAPI local server & Web UI for 9. Auto_CAD_FnB_Designer."""

from __future__ import annotations

import json
import re
import uuid
import zipfile
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from core.autocad_bridge import open_in_autocad
from core.brand_manager import create_derived_brand_profile, list_brands, load_brand_standards
from core.dxf_exporter import export_layout_plan_dxf
from core.reference_auditor import (
    audit_layout_against_references,
    promote_project_to_reference,
)
from core.schemas import CombinedZonePosition, DishwashType, FloorMode, KitchenCounterMode, SeatingStyle
from core.site_parser import (
    create_site_template_dxf,
    parse_site_dxf,
    parse_site_json,
    parse_site_survey_zip,
)
from core.space_planner import generate_layout_options
from core.tech_drawing_generator import generate_technical_drawings

ROOT = Path(__file__).resolve().parent
BRANDS_ROOT = ROOT / "brands"
SESSIONS_ROOT = (ROOT / "output" / "sessions").resolve()
SESSIONS_ROOT.mkdir(parents=True, exist_ok=True)
_SAFE_SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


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


app = FastAPI(title="Auto CAD FnB Designer", version="1.2.0")


class CreateBrandRequest(BaseModel):
    brand_id: str
    brand_name: str
    base_brand_id: str = "pho_ly_quoc_su"
    file_prefix: Optional[str] = None
    project_subtitle: str = "THIẾT KẾ NỘI THẤT NHÀ HÀNG PHỞ"


@app.get("/", response_class=HTMLResponse)
def serve_ui() -> HTMLResponse:
    ui_file = ROOT / "ui" / "index.html"
    if not ui_file.is_file():
        return HTMLResponse("<h1>UI not found</h1>", status_code=404)
    return HTMLResponse(ui_file.read_text(encoding="utf-8"))


@app.get("/api/health")
def api_health():
    return {"status": "ok", "version": "1.2.0"}


@app.get("/api/brands")
def api_list_brands():
    return {"brands": [b.model_dump() for b in list_brands(BRANDS_ROOT)]}


@app.post("/api/brands")
def api_create_brand(req: CreateBrandRequest):
    path = create_derived_brand_profile(
        brands_root=BRANDS_ROOT,
        brand_id=req.brand_id.strip().lower().replace(" ", "_"),
        brand_name=req.brand_name.strip(),
        base_brand_id=req.base_brand_id,
        file_prefix=req.file_prefix,
        project_subtitle=req.project_subtitle,
    )
    return {"status": "ok", "profile_path": str(path), "brands": [b.model_dump() for b in list_brands(BRANDS_ROOT)]}


@app.get("/api/site-template")
def api_download_site_template():
    tpl = BRANDS_ROOT / "shared" / "site_template.dxf"
    if not tpl.is_file():
        create_site_template_dxf(tpl)
    return FileResponse(path=str(tpl), filename="site_template.dxf")


@app.post("/api/plan")
async def api_generate_plans(
    brand_id: str = Form("pho_ly_quoc_su"),
    custom_brand_name: Optional[str] = Form(None),
    project_name: str = Form("du_an_moi"),
    floor_mode: FloorMode = Form("GROUND_FULL"),
    kitchen_counter_mode: KitchenCounterMode = Form("AUTO"),
    combined_zone_position: CombinedZonePosition = Form("FRONT"),
    seating_style: SeatingStyle = Form("AUTO"),
    include_than_tai: bool = Form(True),
    include_drink_fridge: bool = Form(True),
    dishwash_type: DishwashType = Form("SINK_WASH"),
    width_mm: Optional[float] = Form(None),
    depth_mm: Optional[float] = Form(None),
    site_file: Optional[UploadFile] = File(None),
):
    resolved_brand_id = (brand_id or "").strip() or "pho_ly_quoc_su"
    if custom_brand_name and custom_brand_name.strip():
        import re
        import unicodedata

        raw_name = custom_brand_name.strip()
        existing = {b.brand_name.lower(): b.brand_id for b in list_brands(BRANDS_ROOT)}
        if raw_name.lower() in existing:
            resolved_brand_id = existing[raw_name.lower()]
        else:
            norm = unicodedata.normalize("NFD", raw_name)
            norm = "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")
            norm = norm.replace("đ", "d").replace("Đ", "D").lower()
            slug = re.sub(r"[^a-z0-9]+", "_", norm).strip("_") or "thuong_hieu_moi"
            if not (BRANDS_ROOT / slug / "brand_profile.json").is_file() and not (BRANDS_ROOT / slug / "brand_standards.json").is_file():
                create_derived_brand_profile(
                    brands_root=BRANDS_ROOT,
                    brand_id=slug,
                    brand_name=raw_name,
                    base_brand_id="pho_ly_quoc_su",
                )
            resolved_brand_id = slug

    try:
        standards, master_blocks, ref_dir = load_brand_standards(BRANDS_ROOT, resolved_brand_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    session_id = uuid.uuid4().hex[:10]
    session_dir = SESSIONS_ROOT / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    if site_file is not None and site_file.filename:
        raw_bytes = await site_file.read()
        fname = site_file.filename.lower()
        if fname.endswith(".json"):
            try:
                payload = json.loads(raw_bytes.decode("utf-8"))
                site = parse_site_json(
                    payload, floor_mode=floor_mode, kitchen_counter_mode=kitchen_counter_mode
                )
            except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise HTTPException(status_code=400, detail=f"Invalid JSON site file: {exc}")
        elif fname.endswith(".zip"):
            try:
                site = parse_site_survey_zip(
                    raw_bytes, floor_mode=floor_mode, kitchen_counter_mode=kitchen_counter_mode
                )
            except (ValueError, json.JSONDecodeError, zipfile.BadZipFile) as exc:
                raise HTTPException(status_code=400, detail=f"Invalid survey zip file: {exc}")
        else:
            up_path = session_dir / "site_input.dxf"
            up_path.write_bytes(raw_bytes)
            site = parse_site_dxf(
                up_path,
                site_id=project_name,
                floor_mode=floor_mode,
                kitchen_counter_mode=kitchen_counter_mode,
            )
    else:
        w = width_mm or 6000.0
        d = depth_mm or 13000.0
        site = parse_site_json(
            {"site_id": project_name, "width_mm": w, "depth_mm": d},
            floor_mode=floor_mode,
            kitchen_counter_mode=kitchen_counter_mode,
        )
    site = site.model_copy(
        update={
            "combined_zone_position": combined_zone_position,
            "seating_style": seating_style,
            "include_than_tai": include_than_tai,
            "include_drink_fridge": include_drink_fridge,
            "dishwash_type": dishwash_type,
        }
    )

    plans = generate_layout_options(site, standards)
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

    return {
        "session_id": session_id,
        "brand": standards.brand_overrides.model_dump(),
        "site": site.model_dump(),
        "plans": plan_payloads,
    }


@app.post("/api/deploy")
async def api_deploy_technical_drawings(
    brand_id: str = Form("pho_ly_quoc_su"),
    project_name: str = Form("du_an_moi"),
    session_id: Optional[str] = Form(None),
    dxf_filename: Optional[str] = Form(None),
    approved_file: Optional[UploadFile] = File(None),
):
    try:
        standards, master_blocks, ref_dir = load_brand_standards(BRANDS_ROOT, brand_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    sid = session_id or uuid.uuid4().hex[:10]
    session_dir = SESSIONS_ROOT / sid
    session_dir.mkdir(parents=True, exist_ok=True)

    if approved_file is not None and approved_file.filename:
        approved_path = session_dir / "layout_chot_uploaded.dxf"
        approved_path.write_bytes(await approved_file.read())
    elif session_id and dxf_filename:
        approved_path = _safe_session_file(session_id, dxf_filename)
        if not approved_path.is_file():
            raise HTTPException(status_code=404, detail="Layout DXF not found in session")
    else:
        raise HTTPException(status_code=400, detail="Provide either approved_file or session_id + dxf_filename")

    result, scorecard = generate_technical_drawings(
        approved_layout_dxf=approved_path,
        standards=standards,
        output_dir=session_dir,
        project_name=project_name,
        master_blocks_dxf=master_blocks if master_blocks.is_file() else None,
        reference_brand_dir=ref_dir,
    )

    dxf_name = Path(result.output_dxf_path).name
    boq_name = Path(result.boq_xlsx_path).name
    preview_name = f"{Path(result.output_dxf_path).stem}_preview.png"
    preview_path = session_dir / preview_name
    return {
        "session_id": sid,
        "result": result.model_dump(),
        "scorecard": scorecard.model_dump(),
        "dxf_download_url": f"/api/download/{sid}/{dxf_name}",
        "boq_download_url": f"/api/download/{sid}/{boq_name}",
        "preview_png_url": f"/api/download/{sid}/{preview_name}" if preview_path.is_file() else None,
    }


@app.post("/api/promote-reference")
async def api_promote_reference(
    brand_id: str = Form("pho_ly_quoc_su"),
    project_name: str = Form("du_an_chot"),
    finalized_file: UploadFile = File(...),
):
    _, _, ref_dir = load_brand_standards(BRANDS_ROOT, brand_id)
    tmp_path = SESSIONS_ROOT / f"promote_{uuid.uuid4().hex[:8]}.dxf"
    tmp_path.write_bytes(await finalized_file.read())
    try:
        archived = promote_project_to_reference(tmp_path, ref_dir, project_name=project_name)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return {"status": "ok", "archived_path": str(archived)}


@app.post("/api/open-autocad")
def api_open_in_autocad(session_id: str = Form(...), filename: str = Form(...)):
    target = _safe_session_file(session_id, filename)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    try:
        open_in_autocad(target)
        return {"status": "ok", "opened": str(target)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"AutoCAD COM error: {exc}")


@app.get("/api/download/{session_id}/{filename}")
def api_download(session_id: str, filename: str):
    target = _safe_session_file(session_id, filename)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path=str(target), filename=target.name)
