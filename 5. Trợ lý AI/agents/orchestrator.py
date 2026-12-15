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
from config.schemas.models import (
    BriefItem,
    DimensionsMM,
    ProjectBrief,
    SelectionItem,
    SpatialLayout,
)
from memory.db import MemoryStore
from skills.registry import SkillRegistry

BASE_DIR = Path(__file__).resolve().parent.parent
TMP_DIR = BASE_DIR / "tmp"

_RULE_TRIGGERS = ("từ sau", "nhớ rằng", "luôn luôn", "quy tắc", "mặc định", "lưu quy tắc", "lần sau nhớ")
_STUDY_TRIGGERS = ("lên học", "học tiếp", "tự học", "nghiên cứu kênh", "tìm hiểu kênh", "soạn quy chuẩn", "chấm chéo")
_SKILL_TRIGGERS = ("tạo chức năng", "thêm chức năng", "viết thêm lệnh", "tạo skill", "tạo tool", "thêm tính năng")
_BUILD3D_TRIGGERS = ("dựng tủ", "vẽ tủ", "tạo tủ", "dựng kệ", "vẽ kệ", "dựng vách", "vẽ vách", "dựng bàn", "dựng khối")
_WIN_PATH_RE = re.compile(r'([A-Za-z]:\\[^\n\r"<>*?|]+)')
_FORBIDDEN_PATHS = ("c:\\windows", "c:\\program files", "c:\\programdata", "\\appdata\\")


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

    def build_unified_context(self, query: str, chat_id: str = "default") -> str:
        """Assemble full Unified Recall context: Rules + Notes + 100/100 Knowledge + Design DNA + Recent Chat."""
        parts: list[str] = []

        rules = self.memory.retrieve_relevant_rules(query, limit=5)
        if rules:
            parts.append("QUY TẮC CÁ NHÂN ĐÃ LƯU:\n" + "\n".join(f"- [{r['scope']}] {r['content']}" for r in rules))

        kb = self.memory.search_knowledge(query, limit=3)
        if kb:
            parts.append("KIẾN THỨC ĐÃ TỰ HỌC (100/100):\n" + "\n".join(f"- {k['topic']}: {k['content'][:450]}" for k in kb))

        notes = self.memory.search_notes(query, limit=3)
        if notes:
            parts.append("GHI CHÚ KỸ THUẬT / VẬT LIỆU LIÊN QUAN:\n" + "\n".join(f"- {n['content'][:250]}" for n in notes))

        dna = self.portfolio._load_dna()
        if dna.get("projects_analyzed", 0) > 0:
            parts.append(f"PHONG CÁCH CÁ NHÂN (PERSONAL DESIGN DNA):\n{dna.get('style_summary', '')[:500]}")

        cases = self.memory.search_similar_cases(query, limit=2)
        if cases and cases[0].get("score", 0) > 0:
            parts.append("CÔNG TRÌNH CŨ TƯƠNG ĐỒNG:\n" + "\n".join(f"- {c['project_name']}" for c in cases))

        recent = self.memory.get_recent_chat(chat_id, limit=10)
        if recent:
            hist = "\n".join(f"{m['role'].upper()}: {m['content'][:220]}" for m in recent)
            parts.append(f"LỊCH SỬ HỘI THOẠI GẦN NHẤT:\n{hist}")

        return "\n\n".join(parts) if parts else "(Chưa có tri thức nền lưu trước đó)"

    def detect_addressed_persona(self, text: str) -> str:
        """Return 'critic' (MAI), 'both' (MỘC + MAI), or 'maker' (MỘC)."""
        low = text.lower().strip()
        if any(k in low for k in ("các em", "2 em", "hai em", "cả 2", "cả hai", "mộc và mai", "mai và mộc")):
            return "both"
        if any(k in low for k in ("em mai", "mai ơi", "mai cũng", "mai hãy", "mai kiểm", "@mai_phe_binh_bot")):
            return "critic"
        if re.match(r"^mai[\s,.:!]", low):
            return "critic"
        return "maker"

    async def handle_critic_message(self, text: str, chat_id: str = "default") -> str:
        """Respond strictly as MAI (Critic / QA persona) using shared Unified Recall memory."""
        unified_ctx = self.build_unified_context(text, chat_id=chat_id)
        self.memory.add_chat_message(chat_id, "user", text)
        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                reply = await self.router.chat_text(
                    agent_name="standard_critic",
                    system_prompt=(
                        "Bạn là MAI — Chuyên gia Phê bình, Kiểm định & Chấm chéo kỹ thuật nội thất "
                        "(chuyên đối chiếu công thái học VN, vật liệu An Cường/Corona, bắt lỗi MỘC và giữ nguyên mục mở chờ Sếp chốt). "
                        "Xưng 'em MAI', trả lời ngắn gọn, sắc bén, tuyệt đối không nhận nhầm mình là MỘC.\n\n"
                        f"{unified_ctx}"
                    ),
                    user_prompt=text,
                )
            except Exception as exc:
                reply = f"Em MAI đã ghi nhận ạ (lỗi LLM tạm thời: {exc})."
        else:
            reply = "Em MAI đã ghi nhận và sẵn sàng chấm chéo với MỘC ạ."
        self.memory.add_chat_message(chat_id, "critic_mai", reply)
        return reply

    async def handle_message(self, text: str, source: str = "telegram", chat_id: str = "default") -> dict[str, Any]:
        """Main conversational entrypoint with Unified Recall + 10-turn Chat Memory."""
        rule_proposal = self.detect_user_rule_proposal(text)
        triage = await self.zalo.triage_and_store(text, source=source)
        relevant_rules = self.memory.retrieve_relevant_rules(text, limit=5)
        unified_ctx = self.build_unified_context(text, chat_id=chat_id)
        self.memory.add_chat_message(chat_id, "user", text)

        reply = ""
        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                reply = await self.router.chat_text(
                    agent_name="orchestrator",
                    system_prompt=(
                        "Bạn là MỘC — Trợ lý AI Thiết kế Nội thất (SketchUp 2023 + 3ds Max 2023 Chaos Corona). "
                        "Trả lời ngắn gọn, chính xác, thực chiến bằng tiếng Việt dựa trên toàn bộ trí nhớ dưới đây:\n\n"
                        f"{unified_ctx}"
                    ),
                    user_prompt=text,
                )
            except Exception as exc:
                reply = f"(Chế độ ngoại tuyến LLM: {exc})"
        else:
            reply = f"Đã phân loại tin nhắn: [{triage.category}] {triage.summary}"

        self.memory.add_chat_message(chat_id, "assistant", reply)
        return {
            "reply": reply,
            "triage": triage.model_dump(),
            "rule_proposal": rule_proposal,
            "applied_rules_count": len(relevant_rules),
        }

    def extract_windows_path(self, text: str) -> Optional[str]:
        """Extract a Windows folder path (e.g. D:\\CongTrinh) from natural text, blocking OS folders."""
        m = _WIN_PATH_RE.search(text)
        if not m:
            return None
        candidate = m.group(1).strip().rstrip(".,;!?")
        # Trim trailing Vietnamese words if user wrote "D:\CongTrinh đi các em" and full path doesn't exist
        while candidate and not Path(candidate).exists() and " " in candidate:
            candidate = candidate.rsplit(" ", 1)[0].strip()
        if any(bad in candidate.lower() for bad in _FORBIDDEN_PATHS):
            return None
        return candidate

    def detect_autonomous_intent(self, text: str) -> str:
        """Route natural Vietnamese commands to the right autonomous multi-agent workflow."""
        low = text.lower().strip()
        if low.startswith("chốt "):
            return "boss_lock"
        if _WIN_PATH_RE.search(text):
            return "learn_portfolio"
        if any(k in low for k in _STUDY_TRIGGERS):
            return "study_debate"
        if any(k in low for k in _SKILL_TRIGGERS):
            return "create_skill"
        if any(k in low for k in _BUILD3D_TRIGGERS):
            return "build_3d"
        return "general"

    async def prepare_nl_3d_blueprint(self, text: str) -> dict[str, Any]:
        """Parse a natural-language 3D build command -> audit standards -> render 2D Blueprint."""
        brief: Optional[ProjectBrief] = None
        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                brief = await self.router.chat_structured(
                    agent_name="orchestrator",
                    system_prompt=(
                        "Trích xuất yêu cầu dựng đồ nội thất 3D từ câu tiếng Việt thành ProjectBrief (đơn vị mm). "
                        "category thuộc: kitchen_cabinet, wardrobe, tv_console, wall_panel, study_desk, sofa, bed, dining_table. "
                        "Đồ đóng đo dùng build_type='parametric_ruby', đồ rời dùng 'smart_proxy'."
                    ),
                    user_prompt=text,
                    response_model=ProjectBrief,
                )
            except Exception:
                brief = None

        if brief is None or not brief.items:
            low = text.lower()
            cat = "kitchen_cabinet" if "bếp" in low else ("wardrobe" if "áo" in low else ("tv_console" if "tv" in low or "kệ" in low else "wall_panel"))
            nums = [float(n) for n in re.findall(r"\b(\d{3,4})\b", text)]
            w = nums[0] if len(nums) > 0 else 2000.0
            d = nums[1] if len(nums) > 1 else 600.0
            h = nums[2] if len(nums) > 2 else (2600.0 if cat == "wardrobe" else 820.0)
            brief = ProjectBrief(
                project_id=f"NL_{uuid.uuid4().hex[:5].upper()}",
                input_mode="brief_only",
                items=[
                    BriefItem(
                        item_id="ITEM_01",
                        category=cat,
                        build_type="parametric_ruby",
                        custom_requirements=text,
                        dimensions_mm=DimensionsMM(width=w, depth=d, height=h),
                    )
                ],
            )

        audit = self.critic.audit_brief(brief)
        use_brief = audit.suggested_brief if (not audit.passed and audit.suggested_brief) else brief
        layout = SpatialLayout(
            project_id=use_brief.project_id,
            input_mode="brief_only",
            items=use_brief.items,
        )
        bp_path = TMP_DIR / f"nl_bp_{uuid.uuid4().hex[:6]}.png"
        render_blueprint_png(layout, bp_path)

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

    async def synthesize_skill_from_nl(self, text: str) -> dict[str, Any]:
        """Use LLM to synthesize a safe python_tool skill in skills/custom/ from a natural request."""
        from pydantic import BaseModel as _BM

        class _SkillDraft(_BM):
            name: str
            description: str
            code: str

        draft: Optional[_SkillDraft] = None
        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                draft = await self.router.chat_structured(
                    agent_name="skill_builder",
                    system_prompt=(
                        "Viết một Python Tool skill an toàn cho hệ thống nội thất. "
                        "Tên `name` chỉ gồm chữ thường/số/gạch dưới (3-35 ký tự). "
                        "`code` chỉ định nghĩa hàm `def run(params: dict) -> dict:` thuần toán học/chuỗi, "
                        "TUYỆT ĐỐI KHÔNG import subprocess, os, shutil, socket, importlib, không đọc .env."
                    ),
                    user_prompt=text,
                    response_model=_SkillDraft,
                )
            except Exception:
                draft = None

        if draft is None:
            draft = _SkillDraft(
                name=f"custom_calc_{uuid.uuid4().hex[:4]}",
                description=text[:120],
                code="def run(params):\n    w = float(params.get('width_mm', 1000)) / 1000.0\n    h = float(params.get('height_mm', 2700)) / 1000.0\n    return {'area_m2': round(w * h, 2)}\n",
            )

        clean_name = re.sub(r"[^a-z0-9_]", "_", draft.name.lower())[:38].strip("_")
        if len(clean_name) < 3 or not clean_name[0].isalpha():
            clean_name = f"skill_{uuid.uuid4().hex[:6]}"
        return self.skill_builder.propose_skill(
            name=clean_name,
            description=draft.description,
            skill_type="python_tool",
            code=draft.code,
        )
