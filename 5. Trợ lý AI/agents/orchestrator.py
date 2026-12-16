"""Orchestrator Agent — Central Coordinator, Procedural Memory & Blueprint Flow."""
from __future__ import annotations

import asyncio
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
from agents.playbook_distiller import format_playbooks_for_prompt, infer_furniture_category
from agents.portfolio_learner import PortfolioLearner
from agents.skill_builder import SkillBuilder
from agents.standard_critic import StandardCritic
from agents.template_trainer import DesignSessionManager, TemplateTrainer
from agents.vi_intent import IntentDecision, classify_vietnamese_intent, fold_vi, normalize_vietnamese_input
from agents.vision_qa import run_visual_self_correction_loop
from agents.workspace_tools import (
    build_deterministic_grounded_report,
    detect_ungrounded_claims,
    format_grounded_evidence,
    query_real_projects,
)
from agents.zalo_watcher import ZaloWatcher
from config.execution_policy import (
    classify_execution_lane,
    normalize_execution_mode,
)
from config.persona_rules import PERSONA_MAI, PERSONA_MOC, PERSONA_SUPERVISOR
from config.schemas.models import (
    BriefItem,
    DimensionsMM,
    ProjectBrief,
    SelectionItem,
    SpatialLayout,
)
from memory.core_markdown import CoreMarkdownMemory
from memory.db import MemoryStore, get_standards_docs_dir
from skills.registry import SkillRegistry

BASE_DIR = Path(__file__).resolve().parent.parent
TMP_DIR = BASE_DIR / "tmp"

_RULE_TRIGGERS = ("từ sau", "nhớ rằng", "luôn luôn", "quy tắc", "mặc định", "lưu quy tắc", "lần sau nhớ")
_STUDY_TRIGGERS = (
    "lên học",
    "học tiếp",
    "tiếp tục học",
    "tiếp tục công việc học",
    "tự học",
    "nghiên cứu kênh",
    "tìm hiểu kênh",
    "soạn quy chuẩn",
    "chấm chéo",
    "đúc kết tiêu chuẩn",
    "học và đúc kết",
    "học và tổng hợp",
)
_SUPERVISOR_DISPATCH_TRIGGERS = (
    "đốc thúc",
    "thúc 2 em",
    "thúc mộc",
    "check 2 em",
    "kiểm tra 2 em",
    "tiếp tục làm việc",
    "tiếp tục công việc",
    "giao việc cho 2 em",
    "giao bài cho 2 em",
)
_PROGRESS_REPORT_TRIGGERS = (
    "đến đâu rồi",
    "tốc độ học",
    "tiến độ",
    "đang làm gì",
    "đã học được gì",
    "kiểm tra tiến độ",
    "báo cáo tiến độ",
    "làm việc như thế nào",
    "làm đến đâu",
)
_VIEW_REPORTS_TRIGGERS = (
    "xem báo cáo",
    "báo cáo chờ duyệt",
    "duyệt báo cáo",
    "danh sách báo cáo",
    "các báo cáo",
    "báo cáo nào",
)
_WORKSPACE_DATA_SIGNALS = (
    "d:\\",
    "e:\\",
    "2026",
    "thư mục",
    "file",
    ".skp",
    ".dwg",
    ".dxf",
    ".max",
    "dự án",
    "công trình",
    "trong kho",
    "lọc ",
    "vào bếp",
    "vào phòng",
    "tủ bếp",
    "tủ áo",
    "zalo",
)
_CORE_CNC_CURRICULUM: tuple[tuple[str, str], ...] = (
    ("kitchen_cabinet", "Quy chuẩn sản xuất CNC Tủ bếp chữ L & chữ I (ván 17/18mm, phụ kiện Hafele/Eurogold/Blum)"),
    ("wardrobe", "Quy chuẩn sản xuất CNC Tủ áo cánh mở & cánh lùa kịch trần (cộng dồn khe hở & nẹp bù tường)"),
    ("tv_console", "Quy chuẩn sản xuất CNC Kệ tivi treo & vách ốp lam sóng phòng khách"),
    ("wall_panel", "Quy chuẩn thi công & CNC Vách ốp đầu giường, nẹp inox & đèn LED âm"),
    ("study_desk", "Quy chuẩn sản xuất CNC Bàn làm việc, bàn học & hệ giá sách kịch trần"),
    ("general", "Quy chuẩn sản xuất CNC Tủ lavabo & tủ giày chống ẩm (nhựa Picomat / MDF lõi xanh)"),
)
_SKILL_TRIGGERS = ("tạo chức năng", "thêm chức năng", "viết thêm lệnh", "tạo skill", "tạo tool", "thêm tính năng")
_BUILD3D_TRIGGERS = ("dựng tủ", "vẽ tủ", "tạo tủ", "dựng kệ", "vẽ kệ", "dựng vách", "vẽ vách", "dựng bàn", "dựng khối")
_SHOP_DRAWING_TRIGGERS = ("bổ kỹ thuật", "bản vẽ bổ", "chốt phương án", "chia khoang", "lên phương án")
_PROJECT_ANALYSIS_TRIGGERS = (
    "tập trung",
    "lọc dự án",
    "lọc các dự án",
    "lọc công trình",
    "xem dự án",
    "dự án nào",
    "công trình nào",
    "dự án mới nhất",
    "công trình mới nhất",
    "file mới nhất",
    "phân tích dự án",
    "phân tích công trình",
    "tổng hợp dự án",
    "trong kho",
    "vào bếp",
    "vào phòng ngủ",
    "vào phòng khách",
)
_INTERRUPT_TRIGGERS = ("dừng lại", "dừng học", "ngừng học", "hủy phiên", "hủy đi", "thôi không làm nữa", "thôi không học", "stop task")
_STEER_PREFIXES = ("sửa lại:", "đổi sang:", "bổ sung:", "lái hướng:", "chỉ đạo:")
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
        self.core_md = CoreMarkdownMemory(root_dir=self.memory.db_path.parent.parent)
        self.router = router or UnifiedLLMRouter()
        self.bridges = bridges or BridgeClient()
        self.registry = registry or SkillRegistry()
        self.critic = StandardCritic()
        self.zalo = ZaloWatcher(self.memory, self.router)
        self.indexer = AssetIndexer(self.memory)
        self.portfolio = PortfolioLearner(self.memory)
        self.skill_builder = SkillBuilder(self.registry, self.memory)
        self.debate = DebateEngine(self.memory, self.router, self.critic, bridges=self.bridges)
        self.template_trainer = TemplateTrainer(self.router, self.memory)
        self.design_sessions = DesignSessionManager(self.router, self.memory)
        self.execution_mode: str = "auto"
        self.auto_pilot_enabled: bool = True
        self._cad_max_task: Optional[asyncio.Task[Any]] = None
        self._cad_max_stop_event: asyncio.Event = asyncio.Event()
        self._template_queue_task: Optional[asyncio.Task[Any]] = None
        self._template_queue_stop_event: asyncio.Event = asyncio.Event()
        self._on_template_trained_callback: Any = None

    def recover_stale_running_study_items(self) -> int:
        """Reset study_queue rows stuck in 'running' (e.g. after a restart/crash) back to 'queued'."""
        if self.debate.is_running():
            return 0
        recovered = 0
        for item in self.memory.list_study_queue():
            if item.get("status") == "running":
                self.memory.update_study_item(item["id"], status="queued")
                recovered += 1
        return recovered

    def pause_all_work(self, reason: str = "Sếp yêu cầu tạm dừng") -> dict[str, Any]:
        """Pause active MỘC-MAI debate, CAD/Max learning, Template Queue, and LAN's autonomous watchdog."""
        self.auto_pilot_enabled = False
        debate_res = self.debate.interrupt_now(reason=reason[:120])
        cad_stopped = self.stop_cad_max_learning()
        tpl_stopped = self.stop_template_queue()
        return {
            "ok": True,
            "auto_pilot_enabled": False,
            "debate_was_running": bool(debate_res.get("was_running")),
            "debate_info": debate_res,
            "cad_max_stopped": cad_stopped,
            "template_queue_stopped": tpl_stopped,
        }

    async def resume_all_work(self, chat_id: Optional[str] = None) -> dict[str, Any]:
        """Re-enable LAN's autonomous watchdog, recover stale items, and immediately kick off the next job."""
        self.auto_pilot_enabled = True
        tick = await self.run_lan_autopilot_tick(chat_id=chat_id)
        return {"ok": True, "auto_pilot_enabled": True, **tick}

    def preempt_with_boss_study(
        self,
        topic: str,
        source_urls: Optional[list[str]] = None,
        chat_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Preempt current background work (saving checkpoint), prioritize Boss's task #1, and run immediately."""
        preempted_debate = self.debate.interrupt_now(reason=f"Ưu tiên lệnh Sếp: {topic[:80]}")
        preempted_cad = self.stop_cad_max_learning()
        self.auto_pilot_enabled = True
        sid = self.memory.enqueue_study_topic(topic, source_urls or [])
        self.debate.prioritize_study(sid)
        target_chat = chat_id or self.debate.messenger.group_chat_id or None
        self.debate.start_queue_background(chat_id=target_chat)
        return {
            "ok": True,
            "study_id": sid,
            "preempted_background": bool(preempted_debate.get("was_running") or preempted_cad),
        }

    async def run_lan_autopilot_tick(self, chat_id: Optional[str] = None) -> dict[str, Any]:
        """Autonomous LAN Supervisor heartbeat:
        Priority 1: study_queue CNC standards (recovering any stale 'running' items).
        Priority 2: auto-seed missing core CNC curriculum topics.
        Priority 3: remaining pending D:\\2026 CAD (.dwg) & 3ds Max (.max) projects (headless, 3 per batch).
        """
        if not self.auto_pilot_enabled:
            return {"action": "paused_by_boss"}
        if self.debate.is_running() or self.is_cad_max_running() or self.is_template_queue_running():
            return {"action": "busy"}

        target_chat = chat_id or self.debate.messenger.group_chat_id or None
        recovered = self.recover_stale_running_study_items()

        # Priority 1: Pending study_queue items
        pending_study = [i for i in self.memory.list_study_queue() if i["status"] in ("queued", "paused")]
        if pending_study:
            started = self.debate.start_queue_background(chat_id=target_chat)
            return {
                "action": "started_study_queue" if started else "busy",
                "recovered": recovered,
                "pending_study": len(pending_study),
            }

        # Priority 2: Missing core CNC curriculum topics
        existing_topics = [i["topic"].lower() for i in self.memory.list_study_queue()]
        for _cat, core_topic in _CORE_CNC_CURRICULUM:
            key = core_topic.split("(")[0].strip().lower()
            if not any(key in t for t in existing_topics):
                sid = self.memory.enqueue_study_topic(core_topic, [])
                self.debate.start_queue_background(chat_id=target_chat)
                return {"action": "seeded_core_cnc", "study_id": sid, "topic": core_topic}

        # Priority 3: Remaining pending CAD (.dwg/.dxf) & 3ds Max (.max) portfolio cases
        cases = self.memory.list_portfolio_cases()
        pending_cad_max = [
            c
            for c in cases
            if (c.get("max_files") and c.get("tier2_max_status") != "done")
            or (c.get("cad_files") and not c.get("extracted_summary", {}).get("cad_deep"))
        ]
        if pending_cad_max:
            started = self.start_deep_cad_max_background(chat_id=target_chat, batch_report_size=3)
            return {
                "action": "started_cad_max_deep" if started else "busy",
                "remaining_projects": len(pending_cad_max),
            }

        # Priority 4: Missing core Golden Templates (5 furniture categories: kitchen -> wardrobe -> tv -> wall -> desk)
        missing_tpls = self.template_trainer.get_missing_core_categories()
        if missing_tpls:
            started = self.start_template_queue_background(chat_id=target_chat)
            return {
                "action": "started_template_queue" if started else "busy",
                "remaining_categories": [c for c, _ in missing_tpls],
            }

        return {"action": "all_done", "recovered": recovered}

    def is_template_queue_running(self) -> bool:
        return self._template_queue_task is not None and not self._template_queue_task.done()

    def stop_template_queue(self) -> bool:
        if not self.is_template_queue_running():
            return False
        self._template_queue_stop_event.set()
        return True

    def set_template_trained_callback(self, cb: Any) -> None:
        self._on_template_trained_callback = cb

    def start_template_queue_background(
        self,
        chat_id: Optional[str] = None,
        categories: Optional[list[str]] = None,
    ) -> bool:
        """Continuously train all missing core furniture categories (MỘC -> MAI -> LAN) without blocking."""
        if self.is_template_queue_running():
            return False
        self._template_queue_stop_event.clear()

        async def _runner() -> None:
            targets = categories or [c for c, _ in self.template_trainer.get_missing_core_categories()]
            for cat in targets:
                if self._template_queue_stop_event.is_set():
                    break
                try:
                    res = await self.template_trainer.train_golden_template(
                        category=cat,
                        user_brief=f"LAN tự động luyện Kiểu mẫu gốc hạng mục {cat}",
                        max_rounds=4,
                        min_rounds=2,
                    )
                    if self._on_template_trained_callback and res.get("ok"):
                        await self._on_template_trained_callback(res, chat_id)
                except Exception:
                    continue

        self._template_queue_task = asyncio.create_task(_runner())
        return True

    def lock_all_pending_templates(self, boss_note: str = "Anh duyệt khóa tất cả") -> dict[str, Any]:
        return self.template_trainer.lock_all_pending_templates(boss_note=boss_note)

    def is_cad_max_running(self) -> bool:
        return self._cad_max_task is not None and not self._cad_max_task.done()

    def start_deep_cad_max_background(
        self,
        chat_id: Optional[str] = None,
        max_projects: Optional[int] = None,
        batch_report_size: int = 3,
    ) -> bool:
        """Start full chunked CAD & 3ds Max deep learning in background if not already running."""
        if self.is_cad_max_running():
            return False
        self._cad_max_stop_event.clear()
        self._cad_max_task = asyncio.create_task(
            self.portfolio.run_deep_cad_max_full(
                messenger=self.debate.messenger,
                chat_id=chat_id,
                batch_report_size=batch_report_size,
                max_projects=max_projects,
                stop_event=self._cad_max_stop_event,
            )
        )
        return True

    def stop_cad_max_learning(self) -> bool:
        """Signal the running CAD/Max background learner to stop cleanly after the current file."""
        was_running = self.is_cad_max_running()
        self._cad_max_stop_event.set()
        return was_running

    def set_execution_mode(self, mode: str) -> str:
        """Set execution lane policy override: 'auto', 'fast', or 'cnc'."""
        self.execution_mode = normalize_execution_mode(mode)
        return self.execution_mode

    def extract_steer_instruction(self, text: str) -> str:
        """Strip steering prefix (e.g. 'đổi sang:') and return clean instruction."""
        raw = (text or "").strip()
        low = raw.lower()
        for pref in _STEER_PREFIXES:
            if low.startswith(pref):
                return raw[len(pref) :].strip()
        return raw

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

    async def execute_approved_blueprint(
        self,
        approval_id: str,
        use_visual_qa: bool = True,
        max_iterations: int = 5,
    ) -> dict[str, Any]:
        record = self.memory.get_approval(approval_id)
        if not record:
            return {"ok": False, "error": f"Không tìm thấy kế hoạch {approval_id}"}
        layout = SpatialLayout.model_validate(record["payload"]["layout"])
        rpc_payload = build_sketchup_layout_payload(layout)
        if use_visual_qa:
            qa_res = await self.build_layout_with_visual_qa(rpc_payload, max_iterations=max_iterations)
            self.memory.update_approval_status(approval_id, "approved" if qa_res.get("ok") else "failed")
            qa_res.setdefault(
                "message",
                f"Đã dựng {len(rpc_payload.get('items', []))} hạng mục & kiểm định 2 góc ({qa_res.get('iterations_used', 1)}/{max_iterations} vòng)",
            )
            return qa_res
        res = await self.bridges.build_sketchup_layout(rpc_payload)
        self.memory.update_approval_status(approval_id, "approved" if res.ok else "failed")
        return res.model_dump()

    # --------------------------------- 3-Bot Golden Template & Design Sessions
    async def train_golden_template(
        self,
        category: str = "kitchen_cabinet",
        reference_image_path: Optional[str] = None,
        user_brief: str = "",
        max_rounds: int = 4,
        min_rounds: int = 2,
        on_progress: Any = None,
    ) -> dict[str, Any]:
        """Run the 3-bot MỘC → MAI → LAN collaborative template training & distillation loop."""
        return await self.template_trainer.train_golden_template(
            category=category,
            reference_image_path=reference_image_path,
            user_brief=user_brief,
            max_rounds=max_rounds,
            min_rounds=min_rounds,
            on_progress=on_progress,
        )

    def lock_golden_template(self, template_id: str, boss_note: str = "") -> dict[str, Any]:
        """Lock a LAN-approved Golden Template and sync its lessons into Playbooks & Rules."""
        return self.template_trainer.lock_template_and_sync_playbook(template_id, boss_note=boss_note)

    async def start_design_session(
        self,
        text: str,
        chat_id: str = "default",
        image_paths: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Start a stateful Mẫu 2 design discussion session using the locked Golden Template."""
        return await self.design_sessions.start_session(text, chat_id=chat_id, image_paths=image_paths)

    async def revise_design_session(self, session_id: str, instruction: str) -> dict[str, Any]:
        """Revise an active design session (v1 → v2 → v3) and re-render Mẫu 2."""
        return await self.design_sessions.revise_session(session_id, instruction)

    def approve_design_session(self, session_id: str) -> dict[str, Any]:
        """Approve & finalize an active design session → auto-render full Mẫu 1 (PNG + Vector PDF) + stage 3D build."""
        return self.design_sessions.approve_and_finalize_session(session_id)

    def build_fast_context(self, query: str, chat_id: str = "default") -> str:
        """Compact context for FAST_OPS lane (<900 chars) to preserve Free-Tier token quota."""
        parts: list[str] = []

        rules = self.memory.retrieve_relevant_rules(query, limit=3)
        if rules:
            parts.append("QUY TẮC:\n" + "\n".join(f"- {r['content'][:120]}" for r in rules))

        tasks = self.memory.list_tasks("open")[:5]
        if tasks:
            parts.append("NHẮC VIỆC MỞ:\n" + "\n".join(f"- #{t['id']} {t['summary'][:90]}" for t in tasks))

        recent = self.memory.get_recent_chat(chat_id, limit=4)
        if recent:
            hist = "\n".join(f"{m['role'].upper()}: {m['content'][:120]}" for m in recent)
            parts.append(f"GẦN NHẤT:\n{hist}")

        ctx = "\n\n".join(parts) if parts else "(Ngữ cảnh gọn — chế độ Fast Ops)"
        return ctx[:900]

    def build_unified_context(self, query: str, chat_id: str = "default") -> str:
        """Assemble full Unified Recall context: Rules + Playbooks + Notes + 100/100 Knowledge + Design DNA + Recent Chat."""
        parts: list[str] = []

        rules = self.memory.retrieve_relevant_rules(query, limit=5)
        if rules:
            parts.append("QUY TẮC CÁ NHÂN ĐÃ LƯU:\n" + "\n".join(f"- [{r['scope']}] {r['content']}" for r in rules))

        playbooks = self.memory.search_playbooks(query, category=infer_furniture_category(query), limit=2)
        if playbooks:
            parts.append(
                "MẪU QUY TRÌNH ĐÃ ĐÚC KẾT (PROCEDURAL PLAYBOOKS 100/100):\n"
                + format_playbooks_for_prompt(playbooks, max_chars=900)
            )

        kb = self.memory.search_knowledge(query, limit=3)
        if kb:
            parts.append("KIẾN THỨC ĐÃ TỰ HỌC (100/100):\n" + "\n".join(f"- {k['topic']}: {k['content'][:450]}" for k in kb))

        notes = self.memory.search_notes(query, limit=3)
        if notes:
            parts.append("GHI CHÚ KỸ THUẬT / VẬT LIỆU LIÊN QUAN:\n" + "\n".join(f"- {n['content'][:250]}" for n in notes))

        dna = self.portfolio._load_dna()
        if dna.get("projects_analyzed", 0) > 0:
            parts.append(f"PHONG CÁCH CÁ NHÂN (PERSONAL DESIGN DNA):\n{dna.get('style_summary', '')[:500]}")

        all_cases = self.memory.list_portfolio_cases()
        if all_cases:
            matched_cases = [c for c in self.memory.search_similar_cases(query, limit=8) if c.get("score", 0) > 0]
            show_cases = matched_cases if matched_cases else all_cases[:8]
            case_lines = [
                f"- {c['project_name']} | Thư mục thật: {c['folder_path']}"
                for c in show_cases
            ]
            parts.append(
                f"KHO CÔNG TRÌNH THẬT ĐÃ LẬP CHỈ MỤC (Tổng {len(all_cases)} công trình — CHỈ trích dẫn từ danh sách thật này):\n"
                + "\n".join(case_lines)
            )

        skp_stats = self.memory.get_skp_catalog_stats()
        if skp_stats["total"] > 0:
            matched_skp = self.memory.search_skp_catalog(query, limit=8)
            show_skp = matched_skp if matched_skp else self.memory.list_skp_catalog(limit=8)
            skp_lines = [
                f"- [{s['source_group']}] {s['project_name']} / {s['file_name']} "
                f"({round(s['size_bytes'] / (1024 * 1024), 1)}MB, {'đã học sâu' if s['learned'] else 'chưa học sâu'}) -> {s['file_path']}"
                for s in show_skp
            ]
            parts.append(
                f"DANH MỤC FILE SKETCHUP (.SKP) THẬT (Tổng {skp_stats['total']} file, đã học sâu {skp_stats['learned']}, chưa học {skp_stats['unlearned']}):\n"
                + "\n".join(skp_lines)
            )

        zalo_stats = self.memory.get_zalo_archive_stats()
        if zalo_stats["total"] > 0:
            recent_zalo = self.memory.list_zalo_archived_files(limit=6)
            z_lines = [
                f"- [{z['category']}] {z['file_name']} ({round(z['size_bytes'] / (1024 * 1024), 2)}MB) -> {z['archived_path']}"
                for z in recent_zalo
            ]
            cats = ", ".join(f"{k}:{v}" for k, v in sorted(zalo_stats["by_category"].items()))
            parts.append(
                f"KHO FILE ZALO TỰ ĐỘNG LƯU (Tổng {zalo_stats['total']} file — {cats}):\n"
                + "\n".join(z_lines)
            )

        recent = self.memory.get_recent_chat(chat_id, limit=10)
        if recent:
            hist = "\n".join(f"{m['role'].upper()}: {m['content'][:220]}" for m in recent)
            parts.append(f"LỊCH SỬ HỘI THOẠI GẦN NHẤT:\n{hist}")

        return "\n\n".join(parts) if parts else "(Chưa có tri thức nền lưu trước đó)"

    def detect_addressed_persona(self, text: str) -> str:
        """Return 'supervisor' (LAN), 'critic' (MAI), 'both' (MỘC + MAI), or 'maker' (MỘC)."""
        low = text.lower().strip()
        # Always check Supervisor (LAN / Quản lý) FIRST so 'Lan quản lý đốc thúc 2 em' routes to LAN, not MỘC+MAI
        if (
            any(
                k in low
                for k in (
                    "quản lý",
                    "tổng quản",
                    "bot quản lý",
                    "em lan",
                    "lan ơi",
                    "lan quản lý",
                    "sếp phó",
                    "@quan_ly_ai_noi_that_bot",
                )
            )
            or re.match(r"^lan[\s,.:!]", low)
        ):
            return "supervisor"
        if any(k in low for k in ("các em", "2 em", "hai em", "cả 2", "cả hai", "mộc và mai", "mai và mộc")):
            return "both"
        if any(k in low for k in ("em mai", "mai ơi", "mai cũng", "mai hãy", "mai kiểm", "@mai_phe_binh_bot")):
            return "critic"
        if re.match(r"^mai[\s,.:!]", low):
            return "critic"
        return "maker"

    def pick_next_missing_cnc_topic(self) -> tuple[str, str]:
        """Select the highest-priority core CNC standard not yet completed in Playbooks or study_queue."""
        existing_cats = {pb.get("category") for pb in self.memory.list_playbooks(active_only=True)}
        done_topics_blob = " ".join(
            str(s.get("topic", "")).lower()
            for s in self.memory.list_study_queue()
            if s.get("status") in ("completed", "running", "queued")
        )
        for cat, title in _CORE_CNC_CURRICULUM:
            if cat != "general" and cat not in existing_cats and title.lower()[:28] not in done_topics_blob:
                return cat, title
        # Fallback: rotate to a fresh practical CNC topic if core list already covered
        count = len(self.memory.list_study_queue()) + 1
        return "general", f"Quy chuẩn sản xuất CNC chi tiết liên kết cam chốt, bản lề & tối ưu nesting xưởng (Đợt #{count})"

    async def handle_supervisor_dispatch_study(
        self,
        text: str,
        chat_id: Optional[str] = None,
        auto_start: bool = True,
    ) -> dict[str, Any]:
        """Executive action for Supervisor LAN: audit real MỘC-MAI progress & actively dispatch 100/100 study."""
        active_st = self.debate.get_active_status()
        queue_items = self.memory.list_study_queue()
        pending_items = [i for i in queue_items if i.get("status") in ("queued", "paused")]
        completed_count = len([i for i in queue_items if i.get("status") == "completed"])
        playbooks = self.memory.list_playbooks(active_only=True)
        skp_stats = self.memory.get_skp_catalog_stats()

        self.memory.add_chat_message(chat_id or "default", "user", text)

        if active_st["running"]:
            reply = (
                f"📋 Em Lan đã kiểm tra tiến độ thật của MỘC & MAI:\n"
                f"• Trạng thái hiện tại: **ĐANG CHẠY** chủ đề #{active_st['study_id']} (Vòng {active_st['round']}): \"{active_st['topic']}\".\n"
                f"• Kho tri thức hiện có: {completed_count} bài đạt 100/100, {len(playbooks)} Playbooks tái sử dụng, {skp_stats['learned']}/{skp_stats['total']} file `.skp` đã học sâu.\n"
                "• Em đang giám sát sát sao 2 em hoàn tất vòng này. Anh cần chỉnh hướng nhắn `/steer <chỉ đạo>` hoặc `dừng lại` để ngắt ngay ạ."
            )
            self.memory.add_chat_message(chat_id or "default", "supervisor", reply)
            return {"ok": True, "action": "already_running", "reply": reply, "study_id": active_st["study_id"]}

        dispatched_id: Optional[int] = None
        dispatched_topic: str = ""
        action = "resumed_queue"

        if pending_items:
            dispatched_id = int(pending_items[0]["id"])
            dispatched_topic = str(pending_items[0]["topic"])
            action = "resumed_queue"
        else:
            _, next_topic = self.pick_next_missing_cnc_topic()
            dispatched_id = self.memory.enqueue_study_topic(next_topic, [])
            dispatched_topic = next_topic
            action = "auto_enqueued_and_started"

        started = False
        if auto_start:
            started = self.debate.start_queue_background(chat_id=chat_id)

        action_note = (
            f"Em thấy hàng đợi học đang trống nên đã **tự lên chủ đề tiêu chuẩn CNC còn thiếu** và giao lệnh chạy ngay:"
            if action == "auto_enqueued_and_started"
            else f"Em đã **kích hoạt chạy tiếp** bài đang chờ trong hàng đợi:"
        )
        reply = (
            f"📋 Em Lan (Quản lý) đã kiểm tra thực tế và phát lệnh cho 2 em MỘC & MAI làm việc ngay:\n"
            f"• Tiến độ thật hiện tại: {completed_count} bài 100/100 | {len(playbooks)} Playbooks CNC | {skp_stats['learned']}/{skp_stats['total']} file `.skp` đã học sâu.\n"
            f"• {action_note}\n"
            f"  👉 **Chủ đề #{dispatched_id}:** {dispatched_topic}\n"
            f"• MỘC đang soạn bản kỹ thuật vòng 1 và MAI sẽ chấm chéo 8 hạng mục CNC đến 100/100 rồi tự đúc kết thành Playbook (0đ).\n"
            "• Anh muốn lái hướng giữa chừng cứ nhắn `/steer <chỉ đạo>` hoặc nhắn `dừng lại` bất cứ lúc nào ạ."
        )
        self.memory.add_chat_message(chat_id or "default", "supervisor", reply)
        return {
            "ok": True,
            "action": action,
            "started": started,
            "study_id": dispatched_id,
            "topic": dispatched_topic,
            "reply": reply,
        }

    def _is_workspace_data_query(self, text: str) -> bool:
        """Return True if the question targets internal folders/projects/files rather than general Q&A."""
        low = (text or "").lower()
        return any(sig in low for sig in _WORKSPACE_DATA_SIGNALS) or bool(_WIN_PATH_RE.search(text or ""))

    def build_real_progress_snapshot(self) -> str:
        """Build 100% factual team progress telemetry from SQLite & LLM router."""
        active_st = self.debate.get_active_status()
        queue_items = self.memory.list_study_queue()
        completed = [i for i in queue_items if i.get("status") == "completed"]
        pending = [i for i in queue_items if i.get("status") in ("queued", "paused")]
        needs_boss = [i for i in queue_items if i.get("status") == "needs_boss"]
        playbooks = self.memory.list_playbooks(active_only=True)
        reports = self.memory.list_reports(limit=20)
        pending_reports = [r for r in reports if r.get("status") == "pending_review"]
        approved_reports = [r for r in reports if r.get("status") == "approved"]
        open_ods = self.memory.list_open_decisions("open")
        skp_stats = self.memory.get_skp_catalog_stats()
        cases = self.memory.list_portfolio_cases()
        cad_total = sum(len(c.get("cad_files", [])) for c in cases)
        max_total = sum(len(c.get("max_files", [])) for c in cases)
        quota = self.router.get_quota_status()
        sup_q = quota.get("supervisor")
        quota_line = (
            f"{sup_q['model']} ({'⚠️ Hết hạn mức 429 — đang chạy tạm Free Pool' if sup_q['limited'] else '✅ Sẵn sàng'})"
            if sup_q
            else "Free Pool 0đ"
        )

        status_line = (
            f"🟢 Đang chạy #{active_st['study_id']} (Vòng {active_st['round']}): {active_st['topic']}"
            if active_st["running"]
            else "⚪ Đang rảnh (chờ lệnh tiếp theo)"
        )
        lines = [
            "📊 BÁO CÁO TIẾN ĐỘ THẬT CỦA ĐỘI NGŨ (MỘC & MAI):",
            f"• Trạng thái hiện tại: {status_line}",
            f"• Hàng đợi tự học 100/100: {len(completed)} bài hoàn thành | {len(pending)} bài chờ | {len(needs_boss)} bài chờ Sếp chốt",
            f"• Báo cáo PDF đã lưu: {len(reports)} báo cáo ({len(pending_reports)} chờ duyệt, {len(approved_reports)} đã duyệt) — gõ `/reports` để xem & duyệt",
            f"• Mẫu quy trình (Playbooks): {len(playbooks)} mẫu sẵn sàng tái sử dụng",
            f"• Kho dữ liệu thật: {len(cases)} công trình | {skp_stats['learned']}/{skp_stats['total']} file `.skp` đã học sâu | {cad_total} file CAD | {max_total} file 3ds Max",
            f"• Mục mở chờ anh chốt: {len(open_ods)} mục",
            f"• Trạng thái Model Quản lý: {quota_line}",
        ]
        if completed:
            latest = completed[-1]
            lines.append(f"• Bài 100/100 gần nhất: #{latest['id']} — {latest['topic']} ({latest['current_round']} vòng)")
        return "\n".join(lines)

    async def handle_supervisor_progress_report(self, text: str, chat_id: str = "default") -> dict[str, Any]:
        """Answer team progress / learning-speed questions accurately (NEVER falls back to folder listing)."""
        self.memory.sync_existing_pdf_reports(get_standards_docs_dir())
        snapshot = self.build_real_progress_snapshot()
        self.memory.add_chat_message(chat_id, "user", text)

        reply = snapshot
        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                reply = await self.router.chat_text(
                    agent_name="supervisor",
                    system_prompt=(
                        f"{PERSONA_SUPERVISOR}\n"
                        "Hãy trả lời trực tiếp câu hỏi về tiến độ/tốc độ làm việc của MỘC & MAI dựa ĐÚNG trên số liệu thật sau "
                        "(không bịa số, không liệt kê tên thư mục ngẫu nhiên, trả lời ngắn gọn <1200 ký tự):\n\n"
                        f"{snapshot}"
                    ),
                    user_prompt=text,
                )
            except Exception:
                reply = snapshot

        self.memory.add_chat_message(chat_id, "supervisor", reply)
        return {"ok": True, "reply": reply, "snapshot": snapshot, "mode": "progress_report"}

    async def handle_supervisor_query(self, text: str, chat_id: str = "default") -> dict[str, Any]:
        """Supervisor LAN Dual-Mode:
        1) Workspace/Project query -> STRICT real-data grounding + anti-hallucination guard.
        2) General real-world Q&A -> Smooth Gemini-like assistant mode as Lan (no forced D:\\2026 dump).
        """
        recent = self.memory.get_recent_chat(chat_id, limit=6)
        hist_block = ""
        if recent:
            hist_block = "\n\nLỊCH SỬ HỘI THOẠI GẦN NHẤT:\n" + "\n".join(
                f"{m['role'].upper()}: {m['content'][:160]}" for m in recent
            )

        norm_text = normalize_vietnamese_input(text) or text
        md_capture = self.core_md.extract_from_chat_turn(text, memory_store=self.memory)
        rule_proposal = None
        if md_capture.get("kind") == "cnc_rule_pending" and md_capture.get("approval_id"):
            rule_proposal = {
                "approval_id": md_capture["approval_id"],
                "scope": "cnc_standard",
                "title": md_capture["entry"][:60],
                "content": md_capture["entry"],
            }
        core_md_ctx = self.core_md.build_prompt_context(max_chars=1200)

        # Mode B: General off-topic real-world Q&A (acts just like asking Gemini directly)
        if not self._is_workspace_data_query(norm_text):
            self.memory.add_chat_message(chat_id, "user", text)
            general_prompt = (
                "Bạn là LAN (Quản lý AI thông minh, am hiểu sâu về thiết kế nội thất, kinh doanh, quản trị, đời sống và công nghệ).\n"
                "- Luôn xưng 'em' hoặc 'em Lan', gọi người dùng là 'anh'.\n"
                "- Trả lời tự nhiên, sâu sắc, thực tế và súc tích như trợ lý Gemini cao cấp.\n"
                "- KHÔNG tự ý nhắc đến thư mục D:\\2026 hay file nội bộ nếu anh không hỏi.\n\n"
                f"{core_md_ctx}"
                f"{hist_block}"
            )
            if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
                try:
                    reply = await self.router.chat_text(
                        agent_name="supervisor",
                        system_prompt=general_prompt,
                        user_prompt=norm_text,
                    )
                except Exception as exc:
                    reply = f"Em Lan tạm thời chưa kết nối được model AI ({exc}). Anh thử lại sau ít giây nhé."
            else:
                reply = "Hiện hệ thống đang ở chế độ ngoại tuyến (chưa có API key hoặc Ollama)."
            self.memory.add_chat_message(chat_id, "supervisor", reply)
            return {
                "reply": reply,
                "evidence": None,
                "unlearned_skp": [],
                "violations": [],
                "grounded_fallback_used": False,
                "mode": "general_gemini",
                "core_md_capture": md_capture,
                "rule_proposal": rule_proposal,
            }

        # Mode A: Strict Real-Data Grounded Project / Workspace Query
        evidence = query_real_projects(self.memory, norm_text, limit=10)
        evidence_text = format_grounded_evidence(evidence)
        self.memory.add_chat_message(chat_id, "user", text)

        reply = ""
        violations: list[str] = []
        grounded_fallback_used = False

        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                reply = await self.router.chat_text(
                    agent_name="supervisor",
                    system_prompt=f"{PERSONA_SUPERVISOR}\n\n{core_md_ctx}\n\n{evidence_text}{hist_block}",
                    user_prompt=norm_text,
                    image_paths=evidence["real_images"] or None,
                )
                violations = detect_ungrounded_claims(reply, evidence)
                if violations:
                    grounded_fallback_used = True
                    reply = build_deterministic_grounded_report(evidence)
            except Exception:
                grounded_fallback_used = True
                reply = build_deterministic_grounded_report(evidence)
        else:
            grounded_fallback_used = True
            reply = build_deterministic_grounded_report(evidence)

        self.memory.add_chat_message(chat_id, "supervisor", reply)
        return {
            "reply": reply,
            "evidence": evidence,
            "unlearned_skp": evidence["unlearned_skp"][:3],
            "violations": violations,
            "grounded_fallback_used": grounded_fallback_used,
            "mode": "workspace_grounded",
            "core_md_capture": md_capture,
            "rule_proposal": rule_proposal,
        }

    async def handle_critic_message(self, text: str, chat_id: str = "default") -> str:
        """Respond strictly as MAI (Critic / QA persona) using shared Unified Recall + USER.md/MEMORY.md."""
        norm_text = normalize_vietnamese_input(text) or text
        self.core_md.extract_from_chat_turn(text, memory_store=self.memory)
        core_md_ctx = self.core_md.build_prompt_context(max_chars=1200)
        unified_ctx = self.build_unified_context(norm_text, chat_id=chat_id)
        self.memory.add_chat_message(chat_id, "user", text)
        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                reply = await self.router.chat_text(
                    agent_name="standard_critic",
                    system_prompt=f"{PERSONA_MAI}\n\n{core_md_ctx}\n\nDựa trên toàn bộ trí nhớ dưới đây để trả lời:\n\n{unified_ctx}",
                    user_prompt=norm_text,
                )
            except Exception as exc:
                reply = f"Em MAI đã ghi nhận ạ (lỗi LLM tạm thời: {exc})."
        else:
            reply = "Em MAI đã ghi nhận và sẵn sàng chấm chéo với MỘC ạ."
        self.memory.add_chat_message(chat_id, "critic_mai", reply)
        return reply

    async def handle_message(self, text: str, source: str = "telegram", chat_id: str = "default") -> dict[str, Any]:
        """Main conversational entrypoint with Execution Lane routing (Fast Ops vs Heavy CNC)."""
        rule_proposal = self.detect_user_rule_proposal(text)
        md_capture = self.core_md.extract_from_chat_turn(text, memory_store=self.memory)
        if not rule_proposal and md_capture.get("kind") == "cnc_rule_pending" and md_capture.get("approval_id"):
            # Surface the pending CNC rule as a 1-tap Telegram approval (otherwise it would stay invisible)
            rule_proposal = {
                "approval_id": md_capture["approval_id"],
                "scope": "cnc_standard",
                "title": md_capture["entry"][:60],
                "content": md_capture["entry"],
            }
        triage = await self.zalo.triage_and_store(text, source=source)
        relevant_rules = self.memory.retrieve_relevant_rules(text, limit=5)

        intent = self.detect_autonomous_intent(text)
        decision = classify_execution_lane(text, intent=intent, mode_override=self.execution_mode)
        if decision.context_mode == "compact":
            # Fast-ops lane has a hard 900-char budget (token saving): core memory only gets the leftover room.
            base_ctx = self.build_fast_context(text, chat_id=chat_id)
            room = 900 - len(base_ctx) - 2
            core_md_ctx = self.core_md.build_prompt_context(max_chars=room) if room >= 250 else ""
            ctx = f"{core_md_ctx}\n\n{base_ctx}" if core_md_ctx else base_ctx
        else:
            core_md_ctx = self.core_md.build_prompt_context(max_chars=1600)
            ctx = f"{core_md_ctx}\n\n{self.build_unified_context(text, chat_id=chat_id)}"

        self.memory.add_chat_message(chat_id, "user", text)

        norm_text = normalize_vietnamese_input(text) or text
        reply = ""
        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                reply = await self.router.chat_text(
                    agent_name=decision.agent_name,
                    system_prompt=f"{PERSONA_MOC}\nDựa trên ngữ cảnh dưới đây để trả lời ngắn gọn, chính xác:\n\n{ctx}",
                    user_prompt=norm_text,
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
            "core_md_capture": md_capture,
            "applied_rules_count": len(relevant_rules),
            "lane": decision.lane,
            "agent_used": decision.agent_name,
            "context_chars": len(ctx),
            "policy_reason": decision.reason,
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
        """Route natural Vietnamese commands (including accent-free & interior slang) to the right autonomous workflow."""
        norm = normalize_vietnamese_input(text)
        low = norm.lower().strip()
        folded = fold_vi(text)

        def _has_any(triggers: tuple[str, ...]) -> bool:
            return any((k in low) or (fold_vi(k) in folded) for k in triggers)

        if self.debate.is_running() or self.is_cad_max_running():
            if _has_any(_INTERRUPT_TRIGGERS):
                return "interrupt_debate"
        if self.debate.is_running():
            if any(low.startswith(p) or folded.startswith(fold_vi(p)) for p in _STEER_PREFIXES):
                return "steer_debate"
        if low.startswith("chốt ") or folded.startswith("chot "):
            return "boss_lock"
        if _WIN_PATH_RE.search(text):
            return "learn_portfolio"
        if _has_any(_VIEW_REPORTS_TRIGGERS):
            return "view_reports"
        if _has_any(_PROGRESS_REPORT_TRIGGERS):
            return "progress_report"
        has_cad_or_max = any(
            k in folded for k in ("file cad", "autocad", "3dsmax", "3ds max", ".dwg", ".dxf", ".max", "cad va", "file max", "cad max")
        )
        has_learn_verb = any(k in folded for k in ("hoc", "quet", "doc", "doc thuc", "tiep tuc", "chay"))
        if has_cad_or_max and has_learn_verb:
            return "deep_learn_cad_max"
        if _has_any(_SUPERVISOR_DISPATCH_TRIGGERS):
            return "supervisor_dispatch"
        if _has_any(_STUDY_TRIGGERS):
            return "study_debate"
        if _has_any(_SKILL_TRIGGERS):
            return "create_skill"
        if _has_any(_SHOP_DRAWING_TRIGGERS):
            return "shop_drawing"
        if _has_any(_BUILD3D_TRIGGERS):
            return "build_3d"
        if _has_any(_PROJECT_ANALYSIS_TRIGGERS):
            return "project_analysis"
        return "general"

    async def classify_intent_smart(self, text: str, chat_id: str = "default") -> IntentDecision:
        """2-Tier Vietnamese Intent Router using recent conversation history + confidence gating."""
        history = self.memory.get_recent_chat(chat_id, limit=8)
        return await classify_vietnamese_intent(text, router=self.router, recent_history=history)

    async def build_layout_with_visual_qa(
        self,
        layout_payload: dict[str, Any],
        max_iterations: int = 5,
        reference_image: Optional[str] = None,
    ) -> dict[str, Any]:
        """Build 3D layout in SketchUp + closed-loop 2-view (Perspective + Elevation) MAI Vision QA (max 5 loops)."""
        out_dir = Path(__file__).resolve().parent.parent / "tmp" / "visual_qa"
        res = await run_visual_self_correction_loop(
            bridges=self.bridges,
            router=self.router,
            layout_payload=layout_payload,
            output_dir=out_dir,
            max_iterations=max_iterations,
            reference_image=reference_image,
        )
        if res.get("ok") and res.get("iterations_used", 0) > 1 and res.get("passed"):
            self.core_md.record_lesson(
                f"Vòng lặp Vision QA 2 góc nhìn tự sửa thành công sau {res['iterations_used']} vòng cho '{layout_payload.get('operation_name', 'layout')}'."
            )
        return res

    async def prepare_nl_3d_blueprint(self, text: str) -> dict[str, Any]:
        """Parse a natural-language 3D build command -> audit standards -> render 2D Blueprint."""
        brief: Optional[ProjectBrief] = None
        cat_hint = infer_furniture_category(text)
        matched_pbs = self.memory.search_playbooks(text, category=cat_hint, limit=2)
        pb_prompt = ""
        if matched_pbs:
            for pb in matched_pbs:
                self.memory.increment_playbook_usage(pb["id"])
            pb_prompt = "\nÁp dụng các mẫu quy chuẩn đã chốt:\n" + format_playbooks_for_prompt(matched_pbs, max_chars=800)

        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                brief = await self.router.chat_structured(
                    agent_name="orchestrator",
                    system_prompt=(
                        "Trích xuất yêu cầu dựng đồ nội thất 3D từ câu tiếng Việt thành ProjectBrief (đơn vị mm). "
                        "category thuộc: kitchen_cabinet, wardrobe, tv_console, wall_panel, study_desk, sofa, bed, dining_table. "
                        f"Đồ đóng đo dùng build_type='parametric_ruby', đồ rời dùng 'smart_proxy'.{pb_prompt}"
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

    async def prepare_shop_drawing(
        self,
        text: str,
        image_paths: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Generate a 4-view CNC Shop Drawing (PNG + PDF) from text/CAD photo, verify math & stage SketchUp approval."""
        from agents.shop_drawing import (
            ShopDrawingSpec,
            build_default_kitchen_4000_spec,
            render_shop_drawing_sheet,
            verify_shop_drawing_math,
        )

        spec: Optional[ShopDrawingSpec] = None
        cat_hint = infer_furniture_category(text)
        matched_pbs = self.memory.search_playbooks(text, category=cat_hint, limit=2)
        pb_prompt = ""
        if matched_pbs:
            for pb in matched_pbs:
                self.memory.increment_playbook_usage(pb["id"])
            pb_prompt = "\nÁp dụng các Playbook CNC 100/100 đã đúc kết:\n" + format_playbooks_for_prompt(matched_pbs, max_chars=900)

        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                hw_catalog = (BASE_DIR / "config" / "hardware_catalog.json").read_text(encoding="utf-8")
                spec = await self.router.chat_structured(
                    agent_name="vision_qa" if image_paths else "orchestrator",
                    system_prompt=(
                        f"{PERSONA_MOC}\n"
                        "Lập thông số Bản vẽ Bổ Kỹ thuật 4 hình chiếu (`ShopDrawingSpec`, đơn vị mm) chuẩn sản xuất CNC.\n"
                        "BẮT BUỘC: tổng `width_mm` của tất cả `modules` PHẢI BẰNG CHÍNH XÁC `overall_width_mm` (sai số 0mm). "
                        "Chọn đúng mã phụ kiện từ bảng Eurogold/Hafele/Blum sau:\n"
                        f"{hw_catalog[:2500]}{pb_prompt}"
                    ),
                    user_prompt=text,
                    response_model=ShopDrawingSpec,
                    image_paths=image_paths,
                )
            except Exception:
                spec = None

        if spec is None or not spec.modules:
            nums = [float(n) for n in re.findall(r"\b(\d{3,4})\b", text)]
            w = nums[0] if len(nums) > 0 else 4000.0
            h = nums[1] if len(nums) > 1 else 2800.0
            spec = build_default_kitchen_4000_spec(width_mm=w, height_mm=h)

        # Auto-balance last module if LLM had minor rounding drift so sheet math is always exact
        math_check = verify_shop_drawing_math(spec)
        if not math_check["ok"] and spec.modules:
            drift = round(spec.overall_width_mm - sum(m.width_mm for m in spec.modules), 1)
            if abs(drift) <= 150 and spec.modules[-1].width_mm + drift > 150:
                spec.modules[-1].width_mm = round(spec.modules[-1].width_mm + drift, 1)
                math_check = verify_shop_drawing_math(spec)

        uid = uuid.uuid4().hex[:6]
        png_path = TMP_DIR / f"shop_drawing_{uid}.png"
        pdf_path = get_standards_docs_dir() / f"shop_drawing_{uid}.pdf"
        files = render_shop_drawing_sheet(spec, png_path=png_path, pdf_path=pdf_path)

        approval_id = f"shop_{uid}"
        self.memory.save_approval(
            approval_id=approval_id,
            approval_type="build_shop_drawing",
            payload={"spec": spec.model_dump(), "math": math_check},
        )
        return {
            "ok": True,
            "approval_id": approval_id,
            "png_path": files["png_path"],
            "pdf_path": files.get("pdf_path"),
            "math": math_check,
            "spec": spec.model_dump(),
        }

    async def execute_approved_shop_drawing(
        self,
        approval_id: str,
        use_visual_qa: bool = True,
        max_iterations: int = 5,
    ) -> dict[str, Any]:
        from agents.shop_drawing import ShopDrawingSpec, shop_spec_to_sketchup_payload

        rec = self.memory.get_approval(approval_id)
        if not rec:
            return {"ok": False, "error": f"Không tìm thấy Bản vẽ Bổ Kỹ thuật {approval_id}"}
        spec = ShopDrawingSpec.model_validate(rec["payload"]["spec"])
        rpc_payload = shop_spec_to_sketchup_payload(spec)
        if use_visual_qa:
            qa_res = await self.build_layout_with_visual_qa(rpc_payload, max_iterations=max_iterations)
            self.memory.update_approval_status(approval_id, "approved" if qa_res.get("ok") else "failed")
            qa_res.setdefault(
                "message",
                f"Đã dựng {len(rpc_payload.get('items', []))} khoang & kiểm định 2 góc ({qa_res.get('iterations_used', 1)}/{max_iterations} vòng)",
            )
            return qa_res
        res = await self.bridges.build_sketchup_layout(rpc_payload)
        self.memory.update_approval_status(approval_id, "approved" if res.ok else "failed")
        return res.model_dump()

    # --------------------------------- 3-Bot Golden Template & Design Sessions
    async def train_golden_template(
        self,
        category: str = "kitchen_cabinet",
        reference_image_path: Optional[str] = None,
        user_brief: str = "",
        max_rounds: int = 4,
        min_rounds: int = 2,
        on_progress: Any = None,
    ) -> dict[str, Any]:
        """Run the 3-bot MỘC → MAI → LAN collaborative template training & distillation loop."""
        return await self.template_trainer.train_golden_template(
            category=category,
            reference_image_path=reference_image_path,
            user_brief=user_brief,
            max_rounds=max_rounds,
            min_rounds=min_rounds,
            on_progress=on_progress,
        )

    def lock_golden_template(self, template_id: str, boss_note: str = "") -> dict[str, Any]:
        """Lock a LAN-approved Golden Template and sync its lessons into Playbooks & Rules."""
        return self.template_trainer.lock_template_and_sync_playbook(template_id, boss_note=boss_note)

    async def start_design_session(
        self,
        text: str,
        chat_id: str = "default",
        image_paths: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Start a stateful Mẫu 2 design discussion session using the locked Golden Template."""
        return await self.design_sessions.start_session(text, chat_id=chat_id, image_paths=image_paths)

    async def revise_design_session(self, session_id: str, instruction: str) -> dict[str, Any]:
        """Revise an active design session (v1 → v2 → v3) and re-render Mẫu 2."""
        return await self.design_sessions.revise_session(session_id, instruction)

    def approve_design_session(self, session_id: str) -> dict[str, Any]:
        """Approve & finalize an active design session → auto-render full Mẫu 1 (PNG + Vector PDF) + stage 3D build."""
        return self.design_sessions.approve_and_finalize_session(session_id)
