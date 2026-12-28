"""MỘC — 3ds Max 2023 & Corona 9 Builder API Server (GĐ 1)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agents.ai_planner import (
    AIPlanRequest,
    AIPlanValidationError,
    AIProviderError,
    MissingAPIKeyError,
    plan_cabinet_with_ai,
)
from agents.cabinet_compiler import compile_cabinet
from agents.preset_builder import PresetCompileRequest, build_preset, build_wardrobe_preset
from agents.schemas import CabinetSpec, CompiledCabinet, FactoryProfile
from agents.skp_exporter import export_skp_abf
from agents.agentic_api import agentic_router
from agents.bridge_hub import bridge_router
from agents.v6_api import router as v6_router

APP_NAME = "moc_builder"
APP_VERSION = "6.5.0"
BASE_DIR = Path(__file__).resolve().parent
FACTORY_PROFILES_DIR = BASE_DIR / "config" / "factory_profiles"

app = FastAPI(title="MOC Studio v6.5 — Hybrid Architectural & Agentic Builder", version=APP_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(v6_router)
app.include_router(bridge_router)
app.include_router(agentic_router)


class CompileResponse(BaseModel):
    spec: CabinetSpec
    compiled: CompiledCabinet


class AIPlanResponse(CompileResponse):
    retries_used: int


class ExportSkpRequest(BaseModel):
    spec: CabinetSpec
    back_thickness_mm: float = 8.0
    output_dir: Optional[str] = None


def load_factory_profile_ids() -> List[str]:
    """Đọc và validate danh sách factory_profiles hợp lệ từ config/factory_profiles/*.json."""
    if not FACTORY_PROFILES_DIR.exists():
        return []
    profiles: List[str] = []
    for path in sorted(FACTORY_PROFILES_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        profile = FactoryProfile.model_validate(data)
        profiles.append(profile.profile_id)
    return profiles


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "app": APP_NAME,
        "version": APP_VERSION,
        "factory_profiles": load_factory_profile_ids(),
    }


@app.post("/preset/compile", response_model=CompileResponse)
def preset_compile(req: PresetCompileRequest) -> CompileResponse:
    try:
        spec = build_preset(req)
        compiled = compile_cabinet(spec, base_dir=BASE_DIR)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return CompileResponse(spec=spec, compiled=compiled)


@app.post("/audit/compile", response_model=CompiledCabinet)
def audit_compile(spec: CabinetSpec) -> CompiledCabinet:
    try:
        return compile_cabinet(spec, base_dir=BASE_DIR)
    except NotImplementedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/ai/plan", response_model=AIPlanResponse)
def ai_plan(req: AIPlanRequest) -> AIPlanResponse:
    try:
        spec, compiled, retries_used = plan_cabinet_with_ai(req, max_retries=2, base_dir=BASE_DIR)
    except MissingAPIKeyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except AIPlanValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return AIPlanResponse(spec=spec, compiled=compiled, retries_used=retries_used)


@app.post("/export/skp")
def export_skp(req: ExportSkpRequest) -> Dict[str, Any]:
    try:
        compiled = compile_cabinet(req.spec, base_dir=BASE_DIR)
    except NotImplementedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        return export_skp_abf(
            compiled=compiled,
            spec=req.spec,
            out_dir=req.output_dir,
            back_thickness_mm=req.back_thickness_mm,
        )
    except (FileNotFoundError, RuntimeError, TimeoutError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
