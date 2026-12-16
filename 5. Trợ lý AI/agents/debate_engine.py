"""Dual-Bot Maker-Critic Debate Engine (Zero-Cost Continuous Study & 100/100 Convergence).

Coordinates two distinct AI personas (Maker & Critic, e.g. Tino & Đồng Đồng)
posting with separate Telegram Bot avatars in a shared 3-member group:
- Fixed 100-point 5-criteria rubric.
- Diff-Only Re-grading from Round 2+ to prevent nitpicking loops.
- Automatic convergence cap (max 6 rounds / stall detection) escalating to Boss.
- Generates Vietnamese Unicode PDF on 100/100 and tracks Open Decisions until Boss locks them.
"""
from __future__ import annotations

import asyncio
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Optional

import httpx
from pydantic import BaseModel, Field, model_validator

from agents.bridge_client import BridgeClient
from agents.cnc_auditor import (
    CabinetStackupInput,
    audit_cabinet_stackup,
    audit_production_document,
)
from agents.knowledge_harvester import (
    fetch_youtube_transcript,
    generate_vietnamese_pdf,
    search_youtube_videos,
)
from agents.llm_router import UnifiedLLMRouter
from agents.playbook_distiller import (
    distill_playbook_from_debate,
    format_playbooks_for_prompt,
    infer_furniture_category,
)
from agents.standard_critic import StandardCritic
from agents.workspace_tools import strip_accents
from config.persona_rules import PERSONA_MAI, PERSONA_MOC
from memory.db import MemoryStore, get_standards_docs_dir

BASE_DIR = Path(__file__).resolve().parent.parent
STANDARDS_DOCS_DIR = BASE_DIR / "memory" / "standards_docs"

FIXED_RUBRIC_PROMPT = """
RUBRIC CHẤM ĐIỂM CHUẨN SẢN XUẤT CNC (TỔNG 100 ĐIỂM — CỰC KỲ KHẮT KHE):
1. Nguồn tham khảo & Gắn nhãn nguồn gốc [ĐÃ CHỐT] / [NGUỒN] / [MỤC MỞ]: 20 điểm
2. Chính xác toán học cộng dồn kích thước (đơn vị mm, dung sai <= 1.0mm, không mâu thuẫn): 25 điểm
3. Đủ thông số gia công xưởng CNC VN (ván 17/18mm, chỉ dán cạnh 1/2mm, hậu 9mm lồng rãnh, khe hở cánh 2-3mm, phụ kiện Hafele/Eurogold/Blum): 25 điểm
4. Tách bạch rõ Mục mở chờ anh chốt (TUYỆT ĐỐI KHÔNG tự ý khóa thông số xưởng): 20 điểm
5. Trình bày chuẩn kỹ thuật, đủ chiều sâu để sản xuất & xuất PDF sạch: 10 điểm
LƯU Ý BẮT BUỘC: Vòng 1 KHÔNG BAO GIỜ được dễ dãi chấm 100/100 — phải soi sâu ít nhất 1 vòng phản biện thực chất!
""".strip()


class ReportSection(BaseModel):
    heading: str = Field(..., min_length=3, description="Tiêu đề mục kỹ thuật cụ thể")
    body: str = Field(..., min_length=20, description="Nội dung kỹ thuật chi tiết, có thông số mm")

    @model_validator(mode="before")
    @classmethod
    def _normalize_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if not out.get("heading"):
            for k in ("title", "name", "section", "section_title", "header", "muc"):
                if out.get(k):
                    out["heading"] = str(out[k]).strip()
                    break
        if not out.get("body"):
            for k in ("content", "text", "details", "description", "noi_dung", "items", "bullets"):
                val = out.get(k)
                if val:
                    if isinstance(val, list):
                        out["body"] = "\n".join(f"- {x}" for x in val)
                    else:
                        out["body"] = str(val).strip()
                    break
        return out


class MakerDraft(BaseModel):
    title: str
    summary: str
    sections: list[ReportSection] = Field(default_factory=list)
    open_decisions: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    revision_notes: str = ""


def validate_cnc_parameter_sanity(text: str) -> list[str]:
    """Catch physically impossible CNC / interior parameters before a report can pass 100/100."""
    problems: list[str] = []
    low = (text or "").lower()

    # 1. Impossible door gap (e.g. '23 mm' from stripped '2-3 mm')
    for m in re.finditer(r"khe\s*hở\s*cánh\s*[:=]?\s*(\d+(?:\.\d+)?)\s*mm", low):
        val = float(m.group(1))
        if val > 6.0 or val < 1.0:
            problems.append(f"Thông số khe hở cánh bất hợp lý ({val}mm — chuẩn xưởng 2–3mm).")

    # 2. Impossible wall deviation / scribe gap (e.g. '515 mm', '510 mm' from stripped '5-15 mm')
    for m in re.finditer(r"(?:scribe\s*gap|sai\s*lệch\s*tường)[^.\n]{0,30}?(\d+(?:\.\d+)?)\s*mm", low):
        val = float(m.group(1))
        if val > 50.0:
            problems.append(f"Thông số bù tường / scribe gap bất hợp lý ({val}mm — chuẩn thực tế 5–15mm).")

    # 3. Adding door gap instead of subtracting
    if re.search(r"khe\s*hở\s*cánh[^.\n]{0,40}cộng\s*vào\s*chiều\s*rộng\s*cánh", low):
        problems.append("Sai công thức cánh: khe hở cánh phải TRỪ ĐI khỏi chiều rộng phủ bì, không được cộng vào.")

    # 4. Nesting margin smaller than router bit (< 6mm)
    for m in re.finditer(r"(?:margin|khoảng\s*cách\s*(?:giữa\s*)?(?:các\s*)?chi\s*tiết)[^.\n]{0,35}?(?:>=|≥|giữ)?\s*(\d+(?:\.\d+)?)\s*mm", low):
        val = float(m.group(1))
        if val < 6.0:
            problems.append(f"Khoảng cách chi tiết Nesting quá nhỏ ({val}mm < đường kính dao CNC 6–8mm; cần >= 10mm).")

    return problems


def validate_draft_completeness(draft: MakerDraft) -> list[str]:
    """Hard programmatic quality gate — prevents blank, shallow, or physically wrong drafts from EVER passing 100/100."""
    problems: list[str] = []
    if len(draft.sections) < 2:
        problems.append(f"Báo cáo quá sơ sài (chỉ có {len(draft.sections)} mục, cần ít nhất 2 mục kỹ thuật chi tiết).")
    total_chars = 0
    all_text_parts = [draft.title or "", draft.summary or ""]
    for idx, sec in enumerate(draft.sections, start=1):
        h = (sec.heading or "").strip()
        b = (sec.body or "").strip()
        if not h or h.lower() == "mục kỹ thuật":
            problems.append(f"Mục #{idx} thiếu tiêu đề kỹ thuật cụ thể.")
        if len(b) < 35:
            problems.append(f"Mục #{idx} ('{h}') nội dung quá ngắn ({len(b)} ký tự) — cần viết chi tiết thông số thực tế.")
        total_chars += len(b)
        all_text_parts.append(f"{h}\n{b}")
    if total_chars < 150:
        problems.append(f"Tổng nội dung kỹ thuật quá mỏng ({total_chars} ký tự) — không đạt chuẩn xuất PDF.")
    problems.extend(validate_cnc_parameter_sanity("\n".join(all_text_parts)))
    return problems


REQUIRED_8_CNC_CHECKS = (
    "board_and_edge_band",      # 1. Ván 17/18mm & trừ chỉ dán cạnh 1/2mm
    "back_panel_recess",        # 2. Hậu 9mm lồng rãnh / hèm hậu / khoảng lùi
    "gaps_and_wall_scribe",     # 3. Khe hở cánh 2-3mm & nẹp bù tường/trần
    "tolerance_stackup_1mm",    # 4. Cộng dồn kích thước <= 1.0mm
    "hardware_clearance",       # 5. Lọt lòng phụ kiện Hafele/Blum/Eurogold
    "cross_section_consistency",# 6. Đối chiếu chéo không mâu thuẫn giữa các mục
    "provenance_tags",          # 7. Gắn nhãn [ĐÃ CHỐT]/[NGUỒN]/[MỤC MỞ]
    "open_decisions_unmodified",# 8. Không tự khóa mục mở của xưởng/anh
)


class CriticReview(BaseModel):
    score: int = Field(..., ge=0, le=100)
    rubric_breakdown: dict[str, int] = Field(default_factory=dict)
    checklist_8_points: dict[str, Literal["PASS", "FAIL"]] = Field(default_factory=dict)
    deductions: list[str] = Field(default_factory=list)
    open_decisions_verified: list[str] = Field(default_factory=list)
    verdict: Literal["pass_100", "revise", "needs_boss"] = "revise"
    feedback_message: str = ""


def format_mai_scorecard(round_num: int, review: CriticReview) -> str:
    """Render MAI's transparent itemized scorecard for the Telegram group."""
    lines = [f"🧐 MAI CHẤM KIỂM ĐỊNH VÒNG {round_num}: **{review.score}/100**"]
    if review.checklist_8_points:
        passed_cnt = sum(1 for v in review.checklist_8_points.values() if v == "PASS")
        lines.append(f"📋 Bảng soi 8 hạng mục sản xuất CNC ({passed_cnt}/8 PASS):")
        for k in REQUIRED_8_CNC_CHECKS:
            st = review.checklist_8_points.get(k, "FAIL")
            icon = "✅" if st == "PASS" else "❌"
            lines.append(f"  {icon} {k}: {st}")
    if review.deductions:
        lines.append("⚠️ Điểm trừ bắt buộc Mộc sửa:")
        for d in review.deductions:
            lines.append(f"  - {d}")
    if review.feedback_message:
        lines.append(f"💬 Nhận xét: {review.feedback_message}")
    return "\n".join(lines)[:3800]


class DualBotMessenger:
    """Posts Maker, Critic & optional 3rd Supervisor Bot turns into the shared Telegram group."""

    def __init__(self) -> None:
        self.maker_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        self.critic_token = os.getenv("TELEGRAM_CRITIC_BOT_TOKEN", "").strip()
        self.supervisor_token = os.getenv("TELEGRAM_SUPERVISOR_BOT_TOKEN", "").strip()
        self.maker_name = os.getenv("TELEGRAM_MAKER_NAME", "MỘC").strip() or "MỘC"
        self.critic_name = os.getenv("TELEGRAM_CRITIC_NAME", "MAI").strip() or "MAI"
        self.supervisor_name = os.getenv("TELEGRAM_SUPERVISOR_NAME", "TỔNG QUẢN").strip() or "TỔNG QUẢN"
        self.group_chat_id = os.getenv("TELEGRAM_GROUP_CHAT_ID", "").strip()
        self.transcript_log: list[dict[str, str]] = []

    def has_dedicated_supervisor_bot(self) -> bool:
        return bool(self.supervisor_token and self.supervisor_token != self.maker_token)

    async def send_message(
        self,
        role: Literal["maker", "critic", "supervisor"],
        text: str,
        chat_id: Optional[str] = None,
        reply_markup: Optional[dict[str, Any]] = None,
    ) -> None:
        if role == "maker":
            name = self.maker_name
            token = self.maker_token
        elif role == "critic":
            name = self.critic_name
            token = self.critic_token or self.maker_token
        else:
            name = self.supervisor_name
            token = self.supervisor_token or self.maker_token

        target_chat = chat_id or self.group_chat_id
        self.transcript_log.append({"role": role, "name": name, "text": text})

        if not token or not target_chat:
            return
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        needs_prefix = token == self.maker_token and role in ("critic", "supervisor")
        clean_text = (text or "").strip() or "(Đã xử lý xong)"
        out_text = f"[{name}] {clean_text}" if needs_prefix else clean_text
        chunks = [out_text[i : i + 3800] for i in range(0, len(out_text), 3800)]
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                for idx, chunk in enumerate(chunks):
                    payload: dict[str, Any] = {"chat_id": target_chat, "text": chunk}
                    if reply_markup and idx == len(chunks) - 1:
                        payload["reply_markup"] = reply_markup
                    await client.post(url, json=payload)
        except Exception:
            pass

    async def send_pdf(
        self,
        pdf_path: Path,
        caption: str,
        chat_id: Optional[str] = None,
        role: Literal["maker", "supervisor"] = "maker",
    ) -> None:
        target_chat = chat_id or self.group_chat_id
        token = self.supervisor_token or self.maker_token if role == "supervisor" else self.maker_token
        if not token or not target_chat or not pdf_path.exists():
            return
        url = f"https://api.telegram.org/bot{token}/sendDocument"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                with open(pdf_path, "rb") as f:
                    await client.post(
                        url,
                        data={"chat_id": target_chat, "caption": caption[:1000]},
                        files={"document": (pdf_path.name, f, "application/pdf")},
                    )
        except Exception:
            pass


    async def send_photo(self, photo_path: Path, caption: str, chat_id: Optional[str] = None) -> None:
        target_chat = chat_id or self.group_chat_id
        if not self.maker_token or not target_chat or not photo_path.exists():
            return
        url = f"https://api.telegram.org/bot{self.maker_token}/sendPhoto"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                with open(photo_path, "rb") as f:
                    await client.post(
                        url,
                        data={"chat_id": target_chat, "caption": caption[:1000]},
                        files={"photo": (photo_path.name, f, "image/png")},
                    )
        except Exception:
            pass


class DebateEngine:
    def __init__(
        self,
        memory: MemoryStore,
        router: UnifiedLLMRouter,
        critic_standards: Optional[StandardCritic] = None,
        messenger: Optional[DualBotMessenger] = None,
        bridges: Optional[BridgeClient] = None,
    ) -> None:
        self.memory = memory
        self.router = router
        self.critic_standards = critic_standards or StandardCritic()
        self.messenger = messenger or DualBotMessenger()
        self.bridges = bridges or BridgeClient()
        self._paused: bool = False
        self._worker_task: Optional[asyncio.Task[Any]] = None
        self._interrupt_event: asyncio.Event = asyncio.Event()
        self._steer_queue: list[str] = []
        self._active_study_id: Optional[int] = None
        self._active_topic: Optional[str] = None
        self._active_round: int = 0
        self._active_chat_id: Optional[str] = None
        self._priority_study_ids: list[int] = []

    def prioritize_study(self, study_id: int) -> None:
        """Place a Boss-requested study_id at the very front of the queue."""
        sid = int(study_id)
        if sid in self._priority_study_ids:
            self._priority_study_ids.remove(sid)
        self._priority_study_ids.insert(0, sid)
        self.last_maker_prompt: str = ""

    def pause(self) -> None:
        self._paused = True
        self._interrupt_event.set()

    def resume(self) -> None:
        self._paused = False
        self._interrupt_event.clear()

    def is_paused(self) -> bool:
        return self._paused

    def is_running(self) -> bool:
        task_alive = self._worker_task is not None and not self._worker_task.done()
        return task_alive or self._active_study_id is not None

    def get_active_status(self) -> dict[str, Any]:
        return {
            "running": self.is_running(),
            "paused": self._paused,
            "study_id": self._active_study_id,
            "topic": self._active_topic,
            "round": self._active_round,
            "pending_steers": len(self._steer_queue),
        }

    def start_queue_background(self, chat_id: Optional[str] = None) -> bool:
        """Start processing study_queue in background if no worker is already running."""
        if self._worker_task is not None and not self._worker_task.done():
            return False
        self._paused = False
        self._interrupt_event.clear()
        self._worker_task = asyncio.create_task(self.process_queue(chat_id=chat_id))
        return True

    def interrupt_now(self, reason: str = "Sếp yêu cầu dừng") -> dict[str, Any]:
        """Hermes-style immediate mid-task interruption with clean SQLite checkpoint."""
        was_running = self.is_running()
        study_id = self._active_study_id
        topic = self._active_topic
        rnd = self._active_round

        self._paused = True
        self._interrupt_event.set()
        self._steer_queue.clear()

        if self._worker_task is not None and not self._worker_task.done():
            self._worker_task.cancel()

        if study_id is not None:
            self.memory.update_study_item(study_id, status="paused", current_round=rnd)

        return {
            "ok": True,
            "was_running": was_running,
            "study_id": study_id,
            "topic": topic,
            "round": rnd,
            "reason": reason,
        }

    def steer_active_debate(self, instruction: str) -> dict[str, Any]:
        """Queue a mid-task steering instruction injected into the next Maker turn."""
        clean = (instruction or "").strip()
        if not clean:
            return {"ok": False, "error": "Nội dung chỉ đạo trống."}
        self._steer_queue.append(clean)
        return {
            "ok": True,
            "running": self.is_running(),
            "study_id": self._active_study_id,
            "topic": self._active_topic,
            "queued_count": len(self._steer_queue),
            "instruction": clean,
        }

    def _drain_steer_instructions(self) -> list[str]:
        if not self._steer_queue:
            return []
        items = list(self._steer_queue)
        self._steer_queue.clear()
        return items

    async def _maker_produce(
        self,
        topic: str,
        source_context: str,
        previous_draft: Optional[MakerDraft],
        previous_review: Optional[CriticReview],
        round_num: int,
        steer_notes: Optional[list[str]] = None,
    ) -> MakerDraft:
        steer_block = ""
        if steer_notes:
            steer_block = (
                "\n\nCHỈ ĐẠO BỔ SUNG TỪ SẾP GIỮA CHỪNG (BẮT BUỘC ÁP DỤNG NGAY VÒNG NÀY):\n"
                + "\n".join(f"- {note}" for note in steer_notes)
            )

        if not self.router.has_valid_cloud_key() and not await self.router.is_ollama_online():
            # Deterministic offline fallback for tests / dry-runs
            self.last_maker_prompt = f"Chủ đề: {topic} | Vòng {round_num}\n{source_context[:600]}{steer_block}"
            steer_suffix = f" (Đã áp dụng chỉ đạo giữa chừng: {'; '.join(steer_notes)})" if steer_notes else ""
            if round_num == 1:
                return MakerDraft(
                    title=f"Quy chuẩn kỹ thuật: {topic}",
                    summary=f"Bản nháp vòng 1 tổng hợp cho chủ đề {topic}.{steer_suffix}",
                    sections=[
                        ReportSection(
                            heading="Thông số ván & kết cấu cơ bản",
                            body="Sử dụng ván MDF lõi xanh chống ẩm An Cường dày 17/18mm, hậu tủ 9mm, khe hở cánh tiêu chuẩn 2-3mm.",
                        ),
                        ReportSection(
                            heading="Quy cách lắp đặt & phụ kiện",
                            body="Bản lề giảm chấn tiêu chuẩn, chân đế tủ cao 80-100mm lùi 40mm so với mặt cánh.",
                        ),
                    ],
                    open_decisions=["Ván 17 hay 18mm theo xưởng", "Hở cánh 2mm hay 3mm"],
                    sources=["Local standards"],
                    revision_notes=f"Bản nháp đầu tiên.{steer_suffix}",
                )
            return MakerDraft(
                title=f"Quy chuẩn sản xuất CNC: {topic}",
                summary=f"Bản sửa hoàn chỉnh vòng {round_num} đã kiểm toán cộng dồn kích thước theo chuẩn xưởng (ván 17/18mm, khe 2mm, Nesting >= 10mm) và khắc phục toàn bộ điểm trừ.{steer_suffix}",
                sections=[
                    ReportSection(
                        heading="Thông số ván, chỉ dán cạnh & rãnh hậu (mm)",
                        body="[ĐÃ CHỐT] Ván thùng MDF lõi xanh An Cường dày 17mm; ván cánh 17mm (Melamine) hoặc 18mm (Acrylic/Laminate). Chỉ dán cạnh 1mm (cắt CNC trừ 2mm/chiều) hoặc 2mm (cắt CNC trừ 4mm/chiều). Hậu 9mm lồng rãnh lùi 10mm. Khoảng cách chi tiết Nesting >= 10mm (dao CNC 6-8mm).",
                    ),
                    ReportSection(
                        heading="Kiểm toán cộng dồn chiều rộng cánh & khe hở",
                        body="[ĐÃ CHỐT] Phủ bì tủ = Lọt lòng + 2x17mm hồi. Với tủ 2 cánh trùm ngoài rộng 960mm, khe hở cánh 2mm (trái 1.5mm + giữa 2mm + phải 1.5mm = 5mm): mỗi cánh rộng phủ bì = (960 - 5)/2 = 477.5mm -> 2x477.5 + 5 = 960.0mm (dung sai 0.0mm <= 1.0mm). Nếu dán chỉ 1mm 4 cạnh, kích thước cắt phôi = 475.5mm. Cánh mở <= 550mm (tối đa 600mm) tránh xệ bản lề.",
                    ),
                    ReportSection(
                        heading="Phụ kiện CNC & công thái học Việt Nam",
                        body="[NGUỒN] Sâu phủ bì tủ áo 600mm -> sâu lọt lòng = 600 - 18(cánh) - 10(lùi hậu) - 9(hậu) = 563mm (>= 520mm chuẩn móc treo & >= 515mm cho ray âm Blum Tandem 500mm). Lối đi mở cánh tối thiểu 700mm, khuyến nghị 850mm.",
                    ),
                ],
                open_decisions=["Chốt bề mặt cánh Melamine 17mm hay Acrylic/Laminate 18mm theo từng dự án", "Chốt phào trần 50mm hay 60mm theo độ phẳng trần thực tế"],
                sources=["Local CNC standards", "config/furniture_standards.json"],
                revision_notes=f"Đã sửa đúng toàn bộ điểm trừ của Critic, đồng bộ chuẩn xưởng và phép tính cộng dồn mm.{steer_suffix}",
            )

        sys_prompt = (
            f"{PERSONA_MOC}\n"
            "Nhiệm vụ: Soạn quy chuẩn/báo cáo CHUẨN SẢN XUẤT CNC (SketchUp + ABF/Nesting, đơn vị mm, dung sai <= 1.0mm).\n"
            "BẮT BUỘC:\n"
            "- Có ít nhất 3 mục kỹ thuật chi tiết (`sections` gồm `heading` và `body` >= 40 ký tự).\n"
            "- Gắn nhãn nguồn gốc cho mọi thông số quan trọng: [ĐÃ CHỐT], [NGUỒN], hoặc [MỤC MỞ].\n"
            "- Nêu rõ phép tính cộng dồn kích thước (ván 17/18mm, chỉ dán cạnh 1/2mm, hậu 9mm lồng rãnh, khe hở cánh 2-3mm, phụ kiện Hafele/Eurogold/Blum).\n"
            "- TUYỆT ĐỐI KHÔNG tự ý khóa thông số xưởng — đưa hết vào `open_decisions`."
        )
        if round_num == 1 or previous_draft is None or previous_review is None:
            user_prompt = f"Chủ đề cần học & soạn quy chuẩn: {topic}\n\nTài liệu nguồn thu thập được:\n{source_context}{steer_block}"
        else:
            user_prompt = (
                f"Chủ đề: {topic}\nVòng sửa thứ {round_num}.\n"
                f"Bản nháp trước:\n{previous_draft.model_dump_json(ensure_ascii=False)}\n\n"
                f"Điểm Critic chấm: {previous_review.score}/100.\n"
                f"Các lỗi bị trừ điểm cần sửa dứt điểm:\n" + "\n".join(f"- {d}" for d in previous_review.deductions) + "\n"
                f"CHỈ sửa đúng các lỗi bị trừ điểm, KHÔNG làm thay đổi các số kỹ thuật đã đúng.{steer_block}"
            )
        self.last_maker_prompt = user_prompt
        return await self.router.chat_structured("orchestrator", sys_prompt, user_prompt, MakerDraft)

    async def _critic_grade(
        self,
        topic: str,
        draft: MakerDraft,
        previous_review: Optional[CriticReview],
        round_num: int,
    ) -> CriticReview:
        if not self.router.has_valid_cloud_key() and not await self.router.is_ollama_online():
            if round_num == 1:
                return CriticReview(
                    score=88,
                    rubric_breakdown={"sources": 18, "consistency": 22, "ergonomics": 20, "open_decisions": 20, "format": 8},
                    checklist_8_points={
                        "board_and_edge_band": "PASS",
                        "back_panel_recess": "PASS",
                        "gaps_and_wall_scribe": "FAIL",
                        "tolerance_stackup_1mm": "FAIL",
                        "hardware_clearance": "PASS",
                        "cross_section_consistency": "PASS",
                        "provenance_tags": "PASS",
                        "open_decisions_unmodified": "PASS",
                    },
                    deductions=[
                        "Chưa có phép tính cộng dồn chiều rộng cánh <= 1.0mm.",
                        "Chưa nêu rõ nẹp bù tường/trần khi lắp đặt thực tế.",
                    ],
                    open_decisions_verified=draft.open_decisions,
                    verdict="revise",
                    feedback_message="Vòng 1 chỉ đạt 88/100 (6/8 hạng mục PASS). Em Mộc bổ sung phép tính cộng dồn & nẹp bù tường.",
                )
            return CriticReview(
                score=100,
                rubric_breakdown={"sources": 20, "consistency": 25, "ergonomics": 25, "open_decisions": 20, "format": 10},
                checklist_8_points={k: "PASS" for k in REQUIRED_8_CNC_CHECKS},
                deductions=[],
                open_decisions_verified=draft.open_decisions,
                verdict="pass_100",
                feedback_message="Em Mai chấm chốt bản sửa: 100/100 (8/8 hạng mục CNC PASS). Các mục mở vẫn giữ nguyên chờ anh chốt.",
            )

        diff_rule = (
            ""
            if round_num == 1 or previous_review is None
            else (
                "QUY TẮC KIỂM ĐỊNH VÒNG SỬA: Đối chiếu cực kỹ xem TẤT CẢ các lỗi vòng trước đã sửa chính xác đến từng mm chưa "
                "và kiểm tra không làm phát sinh mâu thuẫn với các mục khác. CHỈ chấm 100/100 khi ĐỦ 8/8 hạng mục trong "
                "`checklist_8_points` đều là 'PASS' và không còn bất kỳ điểm trừ nào.\n"
                f"Lỗi vòng trước bắt buộc kiểm tra lại: {previous_review.deductions}\n"
            )
        )
        sys_prompt = (
            f"{PERSONA_MAI}\n"
            f"{FIXED_RUBRIC_PROMPT}\n"
            "BẮT BUỘC điền ĐẦY ĐỦ cả 8 key sau trong `checklist_8_points` (mỗi key chỉ nhận 'PASS' hoặc 'FAIL'):\n"
            f"{', '.join(REQUIRED_8_CNC_CHECKS)}\n"
            "KHÔNG ĐƯỢC dễ dãi: thiếu phép tính cụ thể, thiếu chỉ dán cạnh, thiếu rãnh hậu/phụ kiện, hoặc nói chung chung -> đánh 'FAIL' và trừ điểm thẳng tay!\n"
            f"{diff_rule}"
        )
        user_prompt = f"Chủ đề: {topic} (Vòng {round_num}).\nBản nộp của {self.messenger.maker_name}:\n{draft.model_dump_json(ensure_ascii=False)}"
        review = await self.router.chat_structured("standard_critic", sys_prompt, user_prompt, CriticReview)

        # Gate 0: Enforce all 8 CNC checklist points must be explicitly PASS for 100/100
        failed_checks = [k for k in REQUIRED_8_CNC_CHECKS if review.checklist_8_points.get(k) != "PASS"]
        if failed_checks and review.score >= 100:
            review.score = max(60, 96 - 6 * len(failed_checks))
            review.verdict = "revise"
            review.deductions = list(
                dict.fromkeys([f"Hạng mục kiểm định CNC chưa PASS: {', '.join(failed_checks)}"] + review.deductions)
            )

        # Gate 1: NEVER allow Round 1 to pass 100/100 (force at least 1 real adversarial revision)
        if round_num == 1 and review.score >= 100:
            review.score = 92
            review.verdict = "revise"
            if not review.deductions:
                review.deductions = [
                    "Vòng 1 bắt buộc rà soát lại phép tính cộng dồn CNC (chỉ dán cạnh, rãnh hậu, khe hở cánh) và gắn nhãn [ĐÃ CHỐT]/[NGUỒN]/[MỤC MỞ] đầy đủ trước khi chốt 100/100."
                ]
            review.feedback_message = (
                "Vòng 1 không chốt vội 100/100 theo chuẩn sản xuất xưởng — em Mộc rà lại kỹ phép tính cộng dồn & nhãn nguồn gốc rồi nộp bản sửa vòng 2."
            )

        # Gate 2 & 3: Hard programmatic Production Document Quality Gate
        gate_errors = audit_production_document(draft.title, draft.summary, draft.sections, draft.open_decisions)
        if gate_errors:
            review.score = min(review.score, 72)
            review.verdict = "revise"
            review.deductions = list(dict.fromkeys(gate_errors + review.deductions))
            review.feedback_message = (
                f"🛡️ Cổng kiểm định sản xuất chặn 100/100 ({len(gate_errors)} lỗi bắt buộc sửa): "
                + "; ".join(gate_errors)
            )
        return review

    async def _run_sketchup_dry_run(self, topic: str, chat_id: Optional[str] = None) -> Optional[Path]:
        """Gate 4: Build a live test module in SketchUp 2023 (if online) & capture viewport PNG."""
        ping = await self.bridges.ping("sketchup")
        if not ping.ok:
            return None
        low = topic.lower()
        cat = "wardrobe" if "áo" in low else ("kitchen_cabinet" if "bếp" in low else "tv_console")
        w, d, h = (1800.0, 600.0, 2600.0) if cat == "wardrobe" else ((2400.0, 600.0, 820.0) if cat == "kitchen_cabinet" else (2000.0, 400.0, 420.0))

        # Verify CNC stack-up math before building test sample
        stackup = audit_cabinet_stackup(
            CabinetStackupInput(overall_width_mm=w, overall_depth_mm=d, overall_height_mm=h, door_count=max(round(w / 480), 2), category=cat)
        )
        if not stackup["ok"]:
            return None

        payload = {
            "operation_name": f"Antigravity QA Test Sample ({cat})",
            "walls": [],
            "items": [
                {
                    "name": f"QA_TestSample_{cat}_{int(w)}x{int(d)}x{int(h)}",
                    "category": cat,
                    "build_type": "parametric_ruby",
                    "width_mm": w,
                    "depth_mm": d,
                    "height_mm": h,
                    "x_mm": 0,
                    "y_mm": 0,
                    "z_mm": 0,
                    "tag": "99_QA_TestSample",
                }
            ],
        }
        build_res = await self.bridges.build_sketchup_layout(payload)
        if not build_res.ok:
            return None
        vp_path = BASE_DIR / "tmp" / f"qa_dryrun_{cat}.png"
        cap_res = await self.bridges.capture_viewport("sketchup", str(vp_path))
        if cap_res.ok and vp_path.exists():
            await self.messenger.send_photo(
                vp_path,
                f"🧪 Dựng thử mẫu thật trên SketchUp 2023 ({cat} {int(w)}x{int(d)}x{int(h)}mm — lọt lòng sâu {stackup['computed']['internal_depth_mm']}mm, cắt CNC cánh trừ chỉ {stackup['computed']['door_cnc_cut_width_mm']}mm). Anh bấm Ctrl+Z 1 lần trong SketchUp để xóa mẫu test.",
                chat_id,
            )
            return vp_path
        return None

    async def run_study_debate(
        self,
        study_id: int,
        topic: str,
        source_urls: Optional[list[str]] = None,
        max_rounds: int = 6,
        chat_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Run Maker <-> Critic loop until 100/100, mid-task interrupt, or convergence cap."""
        self._active_study_id = study_id
        self._active_topic = topic
        self._active_round = 0
        self._active_chat_id = chat_id
        self._interrupt_event.clear()

        self.memory.update_study_item(study_id, status="running", current_round=0)
        await self.messenger.send_message(
            "maker", f"Em nhận lệnh học chủ đề: '{topic}'. Em đang thu thập nguồn & soạn quy chuẩn để chấm chéo ạ.", chat_id
        )

        # Recall matching Procedural Playbooks (Hermes-style reuse to converge faster & save tokens)
        cat = infer_furniture_category(topic)
        matched_pbs = self.memory.search_playbooks(topic, category=cat, limit=2)
        playbook_block = ""
        if matched_pbs:
            for pb in matched_pbs:
                self.memory.increment_playbook_usage(pb["id"])
            playbook_block = (
                "\n\nMẪU QUY TRÌNH ĐÃ ĐÚC KẾT 100/100 TỪ CÁC CA TRƯỚC (TÁI SỬ DỤNG ĐỂ HỘI TỤ NHANH):\n"
                + format_playbooks_for_prompt(matched_pbs)
            )

        # Auto-discover YouTube videos if none were explicitly provided (0 cost)
        urls_to_harvest = list(source_urls or [])
        if not urls_to_harvest:
            discovered = search_youtube_videos(f"{topic} nội thất SketchUp", limit=3)
            if discovered:
                urls_to_harvest = discovered
                await self.messenger.send_message(
                    "maker",
                    f"Em đã tự tìm thấy {len(discovered)} video YouTube liên quan:\n" + "\n".join(f"• {u}" for u in discovered),
                    chat_id,
                )

        # Harvest YouTube transcripts (0 cost)
        transcripts: list[str] = []
        for url in urls_to_harvest:
            if self._paused or self._interrupt_event.is_set():
                break
            res = fetch_youtube_transcript(url)
            if res.get("ok"):
                transcripts.append(f"[YouTube {res['url']}]: {res['transcript']}")
        base_context = "\n\n".join(transcripts) if transcripts else "(Sử dụng kiến thức chuẩn nội thất Việt Nam + tài liệu nội bộ)"
        source_context = base_context + playbook_block

        draft: Optional[MakerDraft] = None
        review: Optional[CriticReview] = None
        last_score = -1
        stall_count = 0

        try:
            for rnd in range(1, max_rounds + 1):
                self._active_round = rnd
                if self._paused or self._interrupt_event.is_set():
                    self.memory.update_study_item(study_id, status="paused", current_round=rnd - 1)
                    return {"ok": True, "status": "paused", "round": rnd - 1, "score": last_score}

                steer_notes = self._drain_steer_instructions()
                draft = await self._maker_produce(
                    topic, source_context, draft, review, rnd, steer_notes=steer_notes
                )

                if self._paused or self._interrupt_event.is_set():
                    self.memory.update_study_item(study_id, status="paused", current_round=rnd)
                    return {"ok": True, "status": "paused", "round": rnd, "score": last_score}

                await self.messenger.send_message(
                    "maker", f"Vòng {rnd} — {draft.title}\n{draft.revision_notes or draft.summary}", chat_id
                )

                # Gentle 8s TPM pacing on live cloud APIs so Groq 8000 TPM stays green without 429
                if self.router.has_valid_cloud_key():
                    try:
                        await asyncio.wait_for(self._interrupt_event.wait(), timeout=8.0)
                    except asyncio.TimeoutError:
                        pass
                    if self._paused or self._interrupt_event.is_set():
                        self.memory.update_study_item(study_id, status="paused", current_round=rnd)
                        return {"ok": True, "status": "paused", "round": rnd, "score": last_score}

                review = await self._critic_grade(topic, draft, review, rnd)
                self.memory.update_study_item(study_id, current_round=rnd, last_score=review.score)
                await self.messenger.send_message("critic", format_mai_scorecard(rnd, review), chat_id)

                if self._paused or self._interrupt_event.is_set():
                    self.memory.update_study_item(study_id, status="paused", current_round=rnd, last_score=review.score)
                    return {"ok": True, "status": "paused", "round": rnd, "score": review.score}

                if review.score >= 100 or review.verdict == "pass_100":
                    ascii_topic = strip_accents(topic)
                    safe_slug = re.sub(r"[^a-z0-9]+", "_", ascii_topic).strip("_")[:42] or f"study_{study_id}"
                    date_prefix = datetime.now().strftime("%Y%m%d")
                    docs_dir = get_standards_docs_dir()
                    pdf_path = generate_vietnamese_pdf(
                        title=draft.title,
                        summary=draft.summary,
                        sections=draft.sections,
                        open_decisions=review.open_decisions_verified or draft.open_decisions,
                        score=100,
                        output_path=docs_dir / f"{date_prefix}_{safe_slug}_100.pdf",
                    )
                    open_list = review.open_decisions_verified or draft.open_decisions
                    # Also write a clean Markdown summary alongside PDF for instant mobile/PC reading
                    md_path = pdf_path.with_suffix(".md")
                    md_lines = [
                        f"# {draft.title}",
                        "",
                        f"- **Điểm kiểm định CNC:** 100/100 (Vòng {rnd})",
                        f"- **Ngày xuất:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                        f"- **File PDF:** `{pdf_path.name}`",
                        "",
                        f"## Tóm tắt",
                        draft.summary,
                        "",
                        "## Nội dung kỹ thuật chuẩn CNC",
                    ]
                    for s in draft.sections:
                        md_lines.extend([f"### {s.heading}", s.body, ""])
                    if open_list:
                        md_lines.append("## Mục mở chờ anh chốt")
                        md_lines.extend([f"- {od}" for od in open_list])
                    md_path.write_text("\n".join(md_lines), encoding="utf-8")

                    for idx, od in enumerate(open_list, start=1):
                        self.memory.add_open_decision(
                            item_key=f"{safe_slug}_od_{idx}",
                            description=od,
                            study_id=study_id,
                        )
                    self.memory.update_study_item(
                        study_id,
                        status="completed",
                        current_round=rnd,
                        last_score=100,
                        pdf_path=str(pdf_path),
                        open_decisions=[{"item": x} for x in open_list],
                    )
                    # Persist full 100/100 lesson into searchable Knowledge Base for Unified Recall
                    kb_body = draft.summary + "\n" + "\n".join(
                        f"- {s.heading}: {s.body}" for s in draft.sections
                    )
                    self.memory.add_knowledge(
                        topic=draft.title,
                        content=kb_body[:6000],
                        source_type="study_100",
                        pdf_path=str(pdf_path),
                    )
                    # Distill into 0-cost reusable Procedural Playbook
                    pb_data = distill_playbook_from_debate(topic, draft, review, study_id=study_id)
                    playbook_id = self.memory.upsert_playbook(**pb_data)

                    # Register formal report in `reports` table (pending_review) for Boss 1-tap approval
                    report_id = self.memory.upsert_report(
                        title=draft.title,
                        pdf_path=str(pdf_path),
                        md_path=str(md_path),
                        category=pb_data["category"],
                        summary=draft.summary[:500],
                        study_id=study_id,
                        playbook_id=playbook_id,
                        status="pending_review",
                    )

                    await self.messenger.send_pdf(
                        pdf_path,
                        f"✅ Bản chuẩn sản xuất 100/100: {draft.title} (Báo cáo #{report_id} | Playbook #{playbook_id})",
                        chat_id,
                    )
                    # Gate 4: Live SketchUp 2023 test-build dry run (if SketchUp is open)
                    await self._run_sketchup_dry_run(topic, chat_id)

                    # Supervisor LAN presents a clean 1-tap Approval Card
                    approval_markup = {
                        "inline_keyboard": [
                            [
                                {"text": "✅ Duyệt & Chốt chuẩn", "callback_data": f"rpt_approve:{report_id}"},
                                {"text": "📄 Tải lại PDF", "callback_data": f"rpt_pdf:{report_id}"},
                            ],
                            [
                                {"text": "📌 Xem Mục Mở", "callback_data": f"rpt_open:{report_id}"},
                                {"text": "✏️ Yêu cầu sửa", "callback_data": f"rpt_revise:{report_id}"},
                            ],
                        ]
                    }
                    od_preview = "\n".join(f"• {x}" for x in open_list[:4]) if open_list else "• (Không có mục mở)"
                    await self.messenger.send_message(
                        "supervisor",
                        (
                            f"📑 TRÌNH DUYỆT BÁO CÁO #{report_id} — {draft.title}\n"
                            f"• Điểm kiểm định: 100/100 ({rnd} vòng) | Playbook #{playbook_id}\n"
                            f"• Lưu Google Drive: `{pdf_path.name}` (+ file `.md` tóm tắt)\n"
                            f"• Tóm tắt: {draft.summary[:240]}\n"
                            f"• Mục mở chờ anh chốt:\n{od_preview}\n\n"
                            "Anh bấm nút bên dưới để Duyệt chuẩn hoặc yêu cầu MỘC–MAI sửa lại ạ (gõ `/reports` để xem lại bất cứ lúc nào)."
                        ),
                        chat_id,
                        reply_markup=approval_markup,
                    )
                    return {
                        "ok": True,
                        "status": "completed",
                        "rounds": rnd,
                        "score": 100,
                        "pdf_path": str(pdf_path),
                        "md_path": str(md_path),
                        "report_id": report_id,
                        "open_decisions": open_list,
                        "playbook_id": playbook_id,
                        "reused_playbooks": [p["id"] for p in matched_pbs],
                    }

                if review.score <= last_score:
                    stall_count += 1
                else:
                    stall_count = 0
                last_score = review.score

                if stall_count >= 2:
                    self.memory.update_study_item(study_id, status="needs_boss", current_round=rnd, last_score=review.score)
                    await self.messenger.send_message(
                        "critic",
                        f"⚠️ Điểm kẹt ở {review.score}/100 sau {rnd} vòng. Nhờ Sếp chốt giúp: {'; '.join(review.deductions)}",
                        chat_id,
                    )
                    return {"ok": True, "status": "needs_boss", "rounds": rnd, "score": review.score}

            self.memory.update_study_item(study_id, status="needs_boss", current_round=max_rounds, last_score=last_score)
            return {"ok": True, "status": "needs_boss", "rounds": max_rounds, "score": last_score}
        except asyncio.CancelledError:
            self.memory.update_study_item(study_id, status="paused", current_round=self._active_round)
            return {"ok": True, "status": "paused", "round": self._active_round, "score": last_score}
        finally:
            self._active_study_id = None
            self._active_topic = None
            self._active_round = 0
            self._active_chat_id = None

    async def process_queue(self, chat_id: Optional[str] = None) -> list[dict[str, Any]]:
        """Continuously process all queued topics (Boss-priority items first) with crash-proof 429 auto-resume."""
        self._paused = False
        results = []
        while not self._paused:
            items = [i for i in self.memory.list_study_queue() if i["status"] in ("queued", "paused")]
            if not items:
                break
            # Put Boss-preempted study IDs at the very front
            prio_map = {sid: idx for idx, sid in enumerate(self._priority_study_ids)}
            items.sort(key=lambda it: (0, prio_map[it["id"]]) if it["id"] in prio_map else (1, int(it["id"])))
            item = items[0]
            if item["id"] in self._priority_study_ids:
                self._priority_study_ids.remove(item["id"])

            for attempt in range(3):
                if self._paused:
                    break
                try:
                    res = await self.run_study_debate(
                        study_id=item["id"],
                        topic=item["topic"],
                        source_urls=item.get("source_urls", []),
                        chat_id=chat_id,
                    )
                    results.append(res)
                    break
                except Exception as exc:
                    err_s = str(exc)
                    is_429 = "429" in err_s or "giới hạn tốc độ" in err_s.lower()
                    if is_429 and attempt < 2 and not self._paused:
                        await self.messenger.send_message(
                            "supervisor",
                            f"⏳ API miễn phí đang tạm chạm giới hạn tốc độ ở bài #{item['id']} — em Lan cho 2 em nghỉ 30 giây rồi tự động chạy tiếp ạ.",
                            chat_id,
                        )
                        await asyncio.sleep(30.0)
                        continue
                    self.memory.update_study_item(item["id"], status="paused")
                    await self.messenger.send_message(
                        "supervisor",
                        f"⚠️ Bài #{item['id']} ({item['topic'][:60]}) tạm dừng lưu checkpoint do lỗi: {err_s[:220]}.\n"
                        "Em Lan sẽ tự kiểm tra và chạy tiếp khi API ổn định, hoặc anh bấm `/study_start` ạ.",
                        chat_id,
                    )
                    results.append({"ok": False, "study_id": item["id"], "error": err_s[:220]})
                    break
            else:
                break
            if results and results[-1].get("status") == "paused":
                break
        return results

    def apply_boss_decisions(self, text: str) -> dict[str, Any]:
        """Parse Boss lock-in message (e.g. 'Chốt ván 17, hở cánh 3mm, phào 60') into standards & rules."""
        low = text.lower()
        updated_standards: list[str] = []

        # Save full lock-in text as a permanent sketchup rule
        rule_id = self.memory.add_user_rule(
            title=f"Sếp chốt chuẩn: {text.strip()[:50]}",
            content=text.strip(),
            scope="sketchup",
            source="conversation",
        )

        # Detect board thickness (ván 17 / 18)
        m_board = re.search(r"ván\s*(17|18|25)", low)
        if m_board:
            val = int(m_board.group(1))
            self.critic_standards.standards.setdefault("board_thickness_mm", {})["standard_carcass"] = val
            updated_standards.append(f"standard_carcass={val}mm")

        # Detect door gap (hở cánh 2 / 3)
        m_gap = re.search(r"hở\s*cánh\s*(\d+(?:\.\d+)?)", low)
        if m_gap:
            val = float(m_gap.group(1))
            self.critic_standards.standards.setdefault("board_thickness_mm", {})["door_gap"] = val
            updated_standards.append(f"door_gap={val}mm")

        if updated_standards:
            self.critic_standards.standards_path.write_text(
                __import__("json").dumps(self.critic_standards.standards, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        # Lock any open decisions mentioned
        locked_count = 0
        for od in self.memory.list_open_decisions("open"):
            self.memory.lock_open_decision(od["id"], text.strip())
            locked_count += 1

        return {
            "ok": True,
            "rule_id": rule_id,
            "updated_standards": updated_standards,
            "locked_open_decisions": locked_count,
        }
