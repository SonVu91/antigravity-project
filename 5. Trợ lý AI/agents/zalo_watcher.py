"""Zalo & Message 3-Way Triage Watcher (TASK / NOTE / DESIGN_BRIEF / CHAT).

Supports:
- Mode 1 (Safe, Immediate): Forwarded or pasted Zalo messages/images via Telegram Bot.
- Mode 2 (Optional Whitelist Listener): Config-gated local listener (disabled by default).
"""
from __future__ import annotations

import os
import re
from typing import Optional

from agents.llm_router import UnifiedLLMRouter
from config.schemas.models import TriageResult
from memory.db import MemoryStore

_MATERIAL_PATTERN = re.compile(
    r"(?:an\s*cường|an\s*cuong|ms\s*\d+\s*[a-z]*|vicostone|bq\d+|hafele|blum|kessebohmer|mdf|hdf|melamine|acrylic|laminate)",
    flags=re.IGNORECASE,
)
_TASK_KEYWORDS = ("hạn", "deadline", "giao file", "khảo sát", "lịch hẹn", "ngày mai", "thứ ", "tuần sau", "nhắc tôi")
_DESIGN_KEYWORDS = ("dựng", "mặt bằng", "tủ bếp", "tủ áo", "kệ tv", "phòng khách", "phòng ngủ", "kích thước", "mm", "phong cách")


_DIM_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mm|cm|m2|m)\b|\b\d{3,4}\s*x\s*\d{3,4}\b", flags=re.IGNORECASE)


def heuristic_triage(text: str, project_id: Optional[str] = None) -> TriageResult:
    """Fast deterministic fallback triage when LLM is unavailable."""
    low = text.lower()
    mats = list(dict.fromkeys(m.group(0).strip() for m in _MATERIAL_PATTERN.finditer(text)))

    if any(k in low for k in _TASK_KEYWORDS):
        return TriageResult(
            category="TASK",
            project_id=project_id,
            summary=text.strip()[:200],
            material_codes=mats,
            confidence=0.85,
        )
    if "ghi chú" in low or "báo giá" in low or "lưu ý thợ" in low:
        return TriageResult(
            category="NOTE",
            project_id=project_id,
            summary=text.strip()[:200],
            material_codes=mats,
            confidence=0.88,
        )
    if any(k in low for k in _DESIGN_KEYWORDS) and (_DIM_PATTERN.search(text) or "dựng" in low or "mặt bằng" in low):
        return TriageResult(
            category="DESIGN_BRIEF",
            project_id=project_id,
            summary=text.strip()[:200],
            material_codes=mats,
            confidence=0.82,
        )
    if mats or "thợ" in low:
        return TriageResult(
            category="NOTE",
            project_id=project_id,
            summary=text.strip()[:200],
            material_codes=mats,
            confidence=0.82,
        )
    return TriageResult(category="CHAT", project_id=project_id, summary=text.strip()[:200], confidence=0.7)


class ZaloWatcher:
    def __init__(self, memory: MemoryStore, router: UnifiedLLMRouter) -> None:
        self.memory = memory
        self.router = router
        self.listener_enabled = os.getenv("ZALO_WATCHER_ENABLED", "false").lower() == "true"
        raw_wl = os.getenv("ZALO_WHITELIST_GROUPS", "")
        self.whitelist_groups = [g.strip() for g in raw_wl.split(",") if g.strip()]

    def is_group_allowed(self, group_name: str) -> bool:
        if not self.whitelist_groups:
            return False
        return group_name.strip() in self.whitelist_groups

    async def triage_and_store(
        self,
        text: str,
        source: str = "telegram",
        project_id: Optional[str] = None,
    ) -> TriageResult:
        """Classify message into TASK / NOTE / DESIGN_BRIEF / CHAT and persist to MemoryStore."""
        result: Optional[TriageResult] = None
        if self.router.has_valid_cloud_key() or await self.router.is_ollama_online():
            try:
                result = await self.router.chat_structured(
                    agent_name="zalo_watcher",
                    system_prompt=(
                        "Bạn là trợ lý quản lý công việc thiết kế nội thất. "
                        "Hãy phân loại tin nhắn tiếng Việt vào đúng 1 nhóm: "
                        "TASK (lịch hẹn, deadline, giao file, khảo sát), "
                        "NOTE (mã vật liệu An Cường/Vicostone/Hafele, báo giá, lưu ý thi công), "
                        "DESIGN_BRIEF (yêu cầu dựng 3D, kích thước đồ nội thất, không gian), hoặc CHAT."
                    ),
                    user_prompt=text,
                    response_model=TriageResult,
                )
            except Exception:
                result = None

        if result is None:
            result = heuristic_triage(text, project_id=project_id)

        if result.category == "TASK":
            self.memory.add_task(
                summary=result.summary,
                project_id=result.project_id or project_id,
                due_at=result.due_at,
                source=source,
            )
        elif result.category == "NOTE":
            self.memory.add_note(
                content=result.summary,
                project_id=result.project_id or project_id,
                material_codes=result.material_codes,
                source=source,
            )
        return result
