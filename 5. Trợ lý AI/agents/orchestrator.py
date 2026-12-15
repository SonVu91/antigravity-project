"""Orchestrator Agent — Central Coordinator, Procedural Memory & Blueprint Flow."""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any, Optional

from agents.asset_indexer import AssetIndexer
from agents.bridge_client import BridgeClient
from agents.cad_parser import (
    convert_dwg_to_dxf,
    parse_dxf_geometry,
    parse_sketchup_selection,
    render_blueprint_png,
)
from agents.coder_3d import build_sketchup_layout_payload
from agents.debate_engine import DebateEngine
from agents.llm_router import UnifiedLLMRouter
from agents.portfolio_learner import PortfolioLearner
from agents.skill_builder import SkillBuilder
from agents.standard_critic import StandardCritic
from agents.zalo_watcher import ZaloWatcher
from config.schemas.models import ProjectBrief, SelectionItem, SpatialLayout
from memory.db import MemoryStore
from skills.registry import SkillRegistry

BASE_DIR = Path(__file__).resolve().parent.parent
TMP_DIR = BASE_DIR / "tmp"

_RULE_TRIGGERS = ("từ sau", "nhớ rằng", "luôn luôn", "quy tắc", "mặc định", "lưu quy tắc", "lần sau nhớ")


class Orchestrator:
    def __init__(
        self,
        memory: Optional[MemoryStore] = None,
        router: Optional[UnifiedLLMRouter] = None,
        bridges: Optional[BridgeClient] = None,
        registry: Optional[SkillRegistry] = None,
    ) -> None:
        self.memory = memory or MemoryStore()
        self.router = router or UnifiedLLMRouter()
        self.bridges = bridges or BridgeClient()
        self.registry = registry or SkillRegistry()
        self.critic = StandardCritic()
        self.zalo = ZaloWatcher(self.memory, self.router)
        self.indexer = AssetIndexer(self.memory)
        self.portfolio = PortfolioLearner(self.memory)
        self.skill_builder = SkillBuilder(self.registry, self.memory)
        self.debate = DebateEngine(self.memory, self.router, self.critic)

    def detect_user_rule_proposal(self, text: str) -> Optional[dict[str, Any]]:
        """Detect reusable user rules/preferences from conversation and stage 1-tap approval."""
        low = text.lower()
        if not any(t in low for t in _RULE_TRIGGERS):
            return None

        scope = "global"
        if "sketchup" in low or "tủ" in low or "ván" in low:
            scope = "sketchup"
        elif "3ds max" in low or "corona" in low or "camera" in low or "render" in low:
            scope = "3dsmax"
        elif "zalo" in low:
            scope = "zalo"

        title = re.sub(r"\s+", " ", text.strip())[:60]
        approval_id = f"rule_{uuid.uuid4().hex[:8]}"
        payload = {"title": title, "content": text.strip(), "scope": scope}
        self.memory.save_approval(approval_id=approval_id, approval_type="save_rule", payload=payload)
        return {"approval_id": approval_id, **payload}

    async def prepare_cad_blueprint(
        self,
        cad_file_path: str | Path,
        project_id: str = "PRJ_CAD",
        ceiling_height_mm: float = 2700.0,
    ) -> dict[str, Any]:
        """Parse CAD (.dwg/.dxf), audit standards, render 2D blueprint PNG & stage Telegram approval."""
        dxf_path = convert_dwg_to_dxf(cad_file_path)
        layout = parse_dxf_geometry(dxf_path, project_id=project_id, ceiling_height_mm=ceiling_height_mm)
        bp_path = TMP_DIR / f"blueprint_{project_id}_{uuid.uuid4().hex[:6]}.png"
        render_blueprint_png(layout, bp_path)

        brief = ProjectBrief(
            project_id=project_id,
            input_mode="cad_2d",
            cad_file_path=str(cad_file_path),
            items=layout.items,
        )
        audit = self.critic.audit_brief(brief)

        approval_id = f"bp_{uuid.uuid4().hex[:8]}"
        self.memory.save_approval(
            approval_id=approval_id,
            approval_type="build_blueprint",
            payload={"layout": layout.model_dump(), "audit": audit.model_dump()},
        )
        return {
            "ok": True,
            "approval_id": approval_id,
            "blueprint_image_path": str(bp_path),
            "layout": layout.model_dump(),
            "audit": audit.model_dump(),
        }

    async def prepare_massing_blueprint(
        self,
        project_id: str = "PRJ_MASSING",
        ceiling_height_mm: float = 2700.0,
    ) -> dict[str, Any]:
        """Read currently selected SketchUp massing blocks & prepare Blueprint Confirmation."""
        sel_resp = await self.bridges.get_sketchup_selection()
        if not sel_resp.ok:
            return {"ok": False, "error": sel_resp.error}
        raw_items = sel_resp.data.get("items", [])
        if not raw_items:
            return {"ok": False, "error": "Bạn chưa chọn khối thô nào trong SketchUp 2023."}

        sel_items = [SelectionItem.model_validate(i) for i in raw_items]
        layout = parse_sketchup_selection(sel_items, project_id=project_id, ceiling_height_mm=ceiling_height_mm)
        bp_path = TMP_DIR / f"blueprint_{project_id}_{uuid.uuid4().hex[:6]}.png"
        render_blueprint_png(layout, bp_path)

        approval_id = f"bp_{uuid.uuid4().hex[:8]}"
        self.memory.save_approval(
            approval_id=approval_id,
            approval_type="build_blueprint",
            payload={"layout": layout.model_dump()},
        )
        return {
            "ok": True,
            "approval_id": approval_id,
            "blueprint_image_path": str(bp_path),
            "layout": layout.model_dump(),
        }

    async def execute_approved_blueprint(self, approval_id: str) -> dict[str, Any]:
        record = self.memory.get_approval(approval_id)
        if not record:
            return {"ok": False, "error": f"Không tìm thấy kế hoạch {approval_id}"}
        layout = SpatialLayout.model_validate(record["payload"]["layout"])
        rpc_payload = build_sketchup_layout_payload(layout)
        res = await self.bridges.build_sketchup_layout(rpc_payload)
        self.memory.update_approval_status(approval_id, "approved" if res.ok else "failed")
        return res.model_dump()

    async def handle_message(self, text: str, source: str = "telegram") -> dict[str, Any]:
        """Main conversational entrypoint: checks rules -> triages -> queries LLM with memory."""
        rule_proposal = self.detect_user_rule_proposal(text)
        triage = await self.zalo.triage_and_store(text, source=source)
        relevant_rules = self.memory.retrieve_relevant_rules(text, limit=5)

        reply = ""
        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            rules_ctx = "\n".join(f"- [{r['scope']}] {r['content']}" for r in relevant_rules) or "(chưa có)"
            try:
                reply = await self.router.chat_text(
                    agent_name="orchestrator",
                    system_prompt=(
                        "Bạn là Trợ lý AI Thiết kế Nội thất (SketchUp 2023 + 3ds Max 2023 Chaos Corona). "
                        "Trả lời ngắn gọn, thực tế bằng tiếng Việt.\n"
                        f"Quy tắc cá nhân người dùng đã lưu:\n{rules_ctx}"
                    ),
                    user_prompt=text,
                )
            except Exception as exc:
                reply = f"(Chế độ ngoại tuyến LLM: {exc})"
        else:
            reply = f"Đã phân loại tin nhắn: [{triage.category}] {triage.summary}"

        return {
            "reply": reply,
            "triage": triage.model_dump(),
            "rule_proposal": rule_proposal,
            "applied_rules_count": len(relevant_rules),
        }
