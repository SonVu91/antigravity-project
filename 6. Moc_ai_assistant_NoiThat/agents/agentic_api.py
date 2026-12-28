"""FastAPI Router cho Kho Skill (`/v6/skills/*`) & Smart Agentic Router (`/v6/agent/*`) — MỘC v6.5 GĐ C."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from agents.agentic_router import BrainMode, classify_route, handle_agent_chat
from agents.bridge_hub import BridgeEnqueueRequest, bridge_hub
from agents.ruby_skill_store import (
    SaveSkillRequest,
    delete_skill,
    get_skill,
    get_skill_preview_path,
    list_skills,
    render_skill_ruby,
    save_skill,
)

agentic_router = APIRouter(prefix="/v6", tags=["moc-v65-agentic"])


class SkillRenderRequest(BaseModel):
    params: Dict[str, Any] = Field(default_factory=dict)
    execute_in_sketchup: bool = False
    capture_after: bool = True
    session_id: Optional[str] = None
    wait_timeout_s: float = Field(default=15.0, ge=0.0, le=60.0)


class AgentRoutePreviewRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    selection_context: Optional[Dict[str, Any]] = None
    prefer_skill: bool = True
    force_tier2: bool = False


class AgentChatRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    selection_context: Optional[Dict[str, Any]] = None
    reference_image_base64: Optional[str] = None
    brain_mode: BrainMode = "gemini_api"
    prefer_skill: bool = True
    force_tier2: bool = False
    visual_review: bool = False
    execute_in_sketchup: bool = True
    max_code_retries: int = Field(default=2, ge=0, le=2)
    session_id: Optional[str] = None
    bridge_timeout_s: float = Field(default=20.0, ge=1.0, le=60.0)


# ---------------------------------------------------------------------------
# Endpoints Kho Skill (`library/ruby_skills/`)
# ---------------------------------------------------------------------------

@agentic_router.get("/skills")
def get_v6_skills(category: Optional[str] = None) -> Dict[str, Any]:
    items = list_skills(category=category)
    return {
        "total": len(items),
        "items": items,
    }


@agentic_router.get("/skills/{skill_id}/preview.png")
def get_v6_skill_preview(skill_id: str) -> FileResponse:
    try:
        preview_path = get_skill_preview_path(skill_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if preview_path is None:
        raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' chua co anh preview.")
    return FileResponse(preview_path, media_type="image/png")


@agentic_router.get("/skills/{skill_id}")
def get_v6_skill_detail(skill_id: str, include_preview: bool = True) -> Dict[str, Any]:
    try:
        item = get_skill(skill_id, include_preview=include_preview)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail=f"Khong tim thay skill '{skill_id}'.")
    return item


@agentic_router.post("/skills")
def post_v6_save_skill(req: SaveSkillRequest) -> Dict[str, Any]:
    try:
        saved = save_skill(req)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True, "skill": saved}


@agentic_router.delete("/skills/{skill_id}")
def delete_v6_skill(skill_id: str, force: bool = False) -> Dict[str, Any]:
    try:
        removed = delete_skill(skill_id, force=force)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not removed:
        raise HTTPException(status_code=404, detail=f"Khong tim thay skill '{skill_id}'.")
    return {"ok": True, "deleted": skill_id}


@agentic_router.post("/skills/{skill_id}/render")
def post_v6_render_skill(skill_id: str, req: SkillRenderRequest) -> Dict[str, Any]:
    try:
        rendered = render_skill_ruby(skill_id, overrides=req.params)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    exec_res = None
    if req.execute_in_sketchup:
        rec, _ = bridge_hub.enqueue(
            BridgeEnqueueRequest(
                action="exec_ruby",
                params={
                    "code": rendered["ruby_code"],
                    "operation_name": f"MOC Skill: {rendered['name_vi']}",
                    "capture_after": req.capture_after,
                    "viewport_width": 1280,
                    "viewport_height": 720,
                },
                session_id=req.session_id,
                source="moc_agent",
                wait_timeout_s=req.wait_timeout_s,
            )
        )
        exec_res = rec.to_dict(include_viewport=True)

    return {
        "ok": True if exec_res is None else bool(exec_res.get("ok")),
        "rendered": rendered,
        "execution": exec_res,
    }


# ---------------------------------------------------------------------------
# Endpoints Smart Router & Dual-Brain Agent
# ---------------------------------------------------------------------------

@agentic_router.post("/agent/route")
def post_v6_agent_route(req: AgentRoutePreviewRequest) -> Dict[str, Any]:
    return classify_route(
        prompt=req.prompt,
        selection_context=req.selection_context,
        prefer_skill=req.prefer_skill,
        force_tier2=req.force_tier2,
    )


@agentic_router.post("/agent/chat")
def post_v6_agent_chat(req: AgentChatRequest) -> Dict[str, Any]:
    return handle_agent_chat(
        prompt=req.prompt,
        selection_context=req.selection_context,
        reference_image_base64=req.reference_image_base64,
        brain_mode=req.brain_mode,
        prefer_skill=req.prefer_skill,
        force_tier2=req.force_tier2,
        visual_review=req.visual_review,
        execute_in_sketchup=req.execute_in_sketchup,
        max_code_retries=req.max_code_retries,
        session_id=req.session_id,
        bridge_timeout_s=req.bridge_timeout_s,
    )
