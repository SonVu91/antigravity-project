"""FastAPI Local Server & Entrypoint for Antigravity Interior AI Ecosystem."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal, Optional

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

from agents.orchestrator import Orchestrator
from agents.telegram_bot import InteriorTelegramBot, get_machine_name
from config.schemas.models import ProjectBrief
from memory.db import get_memory_root
from worker.cloud_worker import CloudWorkerAgent

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

orchestrator = Orchestrator()
telegram_bot = InteriorTelegramBot(orchestrator)
cloud_worker = CloudWorkerAgent(orchestrator)


def get_run_mode() -> str:
    """Return 'worker' (Cloud LAN 24/24 mode, no Telegram polling) or 'local' (legacy polling)."""
    raw = os.getenv("RUN_MODE", "").strip().lower()
    if raw in ("worker", "local"):
        return raw
    if cloud_worker.is_configured():
        return "worker"
    return "local"


@asynccontextmanager
async def lifespan(app: FastAPI):
    mode = get_run_mode()
    if mode == "worker":
        logging.getLogger(__name__).info(
            "Starting in RUN_MODE=worker (Telegram polling disabled -> 0%% 409 Conflict)."
        )
        await cloud_worker.start()
    else:
        await telegram_bot.start_polling()
    try:
        yield
    finally:
        if mode == "worker":
            await cloud_worker.stop()
        else:
            await telegram_bot.stop_polling()


app = FastAPI(
    title="Antigravity Interior AI Ecosystem",
    version="1.5.0",
    description="Hybrid Multi-Agent Orchestrator for SketchUp 2023, 3ds Max 2023 (Chaos Corona) & Telegram/Zalo Ops",
    lifespan=lifespan,
)

BASE_DIR = Path(__file__).resolve().parent
_FORBIDDEN_SCAN_PREFIXES = ("c:\\windows", "c:\\program files", "c:\\programdata", "\\appdata\\")


def _validate_scan_directory(directory: Optional[str]) -> Optional[str]:
    if not directory:
        return None
    resolved = str(Path(directory).resolve()).lower()
    if any(p in resolved for p in _FORBIDDEN_SCAN_PREFIXES):
        raise HTTPException(status_code=403, detail="Bị chặn quét thư mục hệ thống nhạy cảm.")
    return directory


@app.middleware("http")
async def api_token_guard(request: Request, call_next):
    expected = os.getenv("APP_API_TOKEN", "").strip()
    if expected and request.url.path not in ("/health", "/docs", "/openapi.json", "/", "/ui"):
        provided = request.headers.get("X-API-Token", "")
        if provided != expected:
            return JSONResponse(status_code=401, content={"ok": False, "error": "Unauthorized: invalid X-API-Token"})
    return await call_next(request)


class TestBoxRequest(BaseModel):
    width_mm: float = 1200.0
    depth_mm: float = 600.0
    height_mm: float = 810.0
    x_mm: float = 0.0
    y_mm: float = 0.0
    z_mm: float = 0.0
    name: Optional[str] = None


class MessageRequest(BaseModel):
    text: str
    source: str = "manual_input"


class SkillProposalRequest(BaseModel):
    name: str
    description: str
    skill_type: Literal["python_tool", "sketchup_ruby", "max_pymxs"]
    code: str


class PathScanRequest(BaseModel):
    directory: Optional[str] = None


class StudyAddRequest(BaseModel):
    topic: str
    source_urls: list[str] = []


class BossLockRequest(BaseModel):
    text: str


class CadParseRequest(BaseModel):
    cad_file_path: str
    project_id: str = "PRJ_CAD_UI"
    ceiling_height_mm: float = 2700.0


@app.get("/", response_class=HTMLResponse)
@app.get("/ui", response_class=HTMLResponse)
async def local_dashboard() -> HTMLResponse:
    html_path = BASE_DIR / "static" / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "service": "antigravity-interior-ai", "version": "1.5.0"}


@app.get("/status")
async def system_status() -> dict[str, Any]:
    return {
        "machine_name": get_machine_name(),
        "run_mode": get_run_mode(),
        "cloud_worker_configured": cloud_worker.is_configured(),
        "memory_dir": str(get_memory_root()),
        "llm": await orchestrator.router.get_runtime_status(),
        "bridges": await orchestrator.bridges.status_all(),
        "telegram_configured": telegram_bot.is_configured(),
        "skills_count": len(orchestrator.registry.list_skills()),
        "open_tasks_count": len(orchestrator.memory.list_tasks("open")),
        "user_rules_count": len(orchestrator.memory.list_user_rules(active_only=True)),
    }


@app.get("/bridges/status")
async def bridges_status() -> dict[str, Any]:
    return await orchestrator.bridges.status_all()


@app.get("/bridges/autocad/summary")
async def autocad_summary() -> dict[str, Any]:
    from bridges.autocad_bridge import get_active_document_summary
    return get_active_document_summary()


@app.post("/bridges/sketchup/test-box")
async def sketchup_test_box(req: TestBoxRequest) -> dict[str, Any]:
    res = await orchestrator.bridges.create_box(
        "sketchup", req.width_mm, req.depth_mm, req.height_mm, req.x_mm, req.y_mm, req.z_mm, req.name
    )
    return res.model_dump()


@app.post("/bridges/max/test-box")
async def max_test_box(req: TestBoxRequest) -> dict[str, Any]:
    res = await orchestrator.bridges.create_box(
        "3dsmax", req.width_mm, req.depth_mm, req.height_mm, req.x_mm, req.y_mm, req.z_mm, req.name
    )
    return res.model_dump()


@app.get("/api/commands")
async def list_vi_commands() -> dict[str, Any]:
    from agents.vi_intent import EXTRA_COMMANDS_HELP, VI_COMMAND_CATALOG

    return {
        "primary": [
            {"command": f"/{cmd}", "description": desc, "group": grp}
            for cmd, desc, grp in VI_COMMAND_CATALOG
        ],
        "extra": [{"command": f"/{cmd}", "description": desc} for cmd, desc in EXTRA_COMMANDS_HELP],
    }


@app.post("/triage")
async def triage_message(req: MessageRequest) -> dict[str, Any]:
    return await orchestrator.handle_message(req.text, source=req.source)


@app.post("/audit-brief")
async def audit_brief(brief: ProjectBrief) -> dict[str, Any]:
    return orchestrator.critic.audit_brief(brief).model_dump()


@app.get("/memory/rules")
async def list_rules() -> dict[str, Any]:
    return {"rules": orchestrator.memory.list_user_rules(active_only=False)}


@app.get("/skills")
async def list_skills() -> dict[str, Any]:
    return {"skills": [s.model_dump() for s in orchestrator.registry.list_skills()]}


@app.post("/skills/propose")
async def propose_skill(req: SkillProposalRequest) -> dict[str, Any]:
    res = orchestrator.skill_builder.propose_skill(req.name, req.description, req.skill_type, req.code)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res)
    return res


@app.post("/assets/scan")
async def scan_assets(req: PathScanRequest) -> dict[str, Any]:
    safe_dir = _validate_scan_directory(req.directory)
    return orchestrator.indexer.scan_directory(safe_dir)


@app.post("/portfolio/scan")
async def scan_portfolio(req: PathScanRequest) -> dict[str, Any]:
    safe_dir = _validate_scan_directory(req.directory)
    return orchestrator.portfolio.run_tier1_scan(safe_dir)


@app.post("/study/add")
async def study_add(req: StudyAddRequest) -> dict[str, Any]:
    sid = orchestrator.memory.enqueue_study_topic(req.topic, req.source_urls)
    return {"ok": True, "study_id": sid, "topic": req.topic}


@app.get("/study/queue")
async def study_queue() -> dict[str, Any]:
    return {"queue": orchestrator.memory.list_study_queue()}


@app.post("/study/run")
async def study_run() -> dict[str, Any]:
    results = await orchestrator.debate.process_queue()
    return {"ok": True, "processed": len(results), "results": results}


@app.post("/study/lock")
async def study_lock(req: BossLockRequest) -> dict[str, Any]:
    return orchestrator.debate.apply_boss_decisions(req.text)


@app.post("/cad/parse")
async def cad_parse(req: CadParseRequest) -> dict[str, Any]:
    raw_path = Path(req.cad_file_path)
    target = raw_path if raw_path.is_absolute() else (BASE_DIR / raw_path)
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Không tìm thấy file CAD: {target}")
    _validate_scan_directory(str(target.parent))
    return await orchestrator.prepare_cad_blueprint(
        cad_file_path=target,
        project_id=req.project_id,
        ceiling_height_mm=req.ceiling_height_mm,
    )


# ------------------------------------ Golden Templates & Design Sessions API
@app.get("/api/templates")
async def api_list_templates() -> dict[str, Any]:
    from agents.category_specs import CORE_TEMPLATE_CATEGORIES

    all_tpls = orchestrator.memory.list_golden_templates(limit=100)
    sessions = orchestrator.memory.list_design_sessions(limit=20)
    missing = orchestrator.template_trainer.get_missing_core_categories()
    return {
        "ok": True,
        "core_categories": [{"category": c, "label": lbl} for c, lbl in CORE_TEMPLATE_CATEGORIES],
        "templates": all_tpls,
        "missing_categories": [{"category": c, "label": lbl} for c, lbl in missing],
        "queue_running": orchestrator.is_template_queue_running(),
        "design_sessions": sessions,
    }


@app.post("/api/templates/train-queue")
async def api_start_template_queue() -> dict[str, Any]:
    missing = orchestrator.template_trainer.get_missing_core_categories()
    if not missing:
        return {"ok": True, "started": False, "message": "Cả 5 hạng mục cốt lõi đều đã có Kiểu mẫu gốc."}
    started = orchestrator.start_template_queue_background()
    return {
        "ok": True,
        "started": started,
        "categories": [c for c, _ in missing],
    }


@app.post("/api/templates/lock-all")
async def api_lock_all_templates() -> dict[str, Any]:
    return orchestrator.lock_all_pending_templates(boss_note="Anh duyệt khóa tất cả qua Web Dashboard")


@app.post("/api/templates/{template_id}/lock")
async def api_lock_single_template(template_id: str) -> dict[str, Any]:
    res = orchestrator.lock_golden_template(template_id, boss_note="Anh duyệt khóa qua Web Dashboard")
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Template not found"))
    return res


@app.get("/api/templates/file")
async def api_serve_template_file(path: str = Query(..., description="Path inside tmp/ or standards_docs/")) -> FileResponse:
    from memory.db import get_standards_docs_dir

    candidate = Path(path).resolve()
    allowed_roots = [
        (BASE_DIR / "tmp").resolve(),
        get_standards_docs_dir().resolve(),
    ]
    if not any(candidate.is_relative_to(r) for r in allowed_roots):
        raise HTTPException(status_code=403, detail="Truy cập file ngoài vùng cho phép.")
    if not candidate.exists() or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy file.")
    return FileResponse(str(candidate))


if __name__ == "__main__":
    host = os.getenv("APP_HOST", "127.0.0.1")
    port = int(os.getenv("APP_PORT", "8000"))
    if host not in ("127.0.0.1", "localhost") and not os.getenv("APP_API_TOKEN", "").strip():
        raise SystemExit("SECURITY ERROR: Refusing to bind non-localhost APP_HOST without APP_API_TOKEN set in .env.")
    uvicorn.run("main:app", host=host, port=port, reload=False)
