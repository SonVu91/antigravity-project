"""OpenClaw-inspired Execution Policy & Lane Router (Fast Ops vs Heavy CNC vs Sandbox Skill).

Prevents everyday personal assistant requests (reminders, quick notes, casual Q&A)
from burning smart-tier Free Pool quota and heavy unified prompts, while keeping
full context + Procedural Playbooks + 8-point CNC hard gates for interior engineering.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

ExecutionLane = Literal["fast_ops", "heavy_cnc", "sandbox_skill"]
ExecutionMode = Literal["auto", "fast", "cnc"]

_HEAVY_INTENTS = frozenset(
    {"build_3d", "shop_drawing", "study_debate", "boss_lock", "learn_portfolio"}
)

_HEAVY_CNC_KEYWORDS: tuple[str, ...] = (
    "ván",
    "chỉ dán cạnh",
    "dán cạnh",
    "hậu tủ",
    "rãnh hậu",
    "khe hở",
    "hở cánh",
    "bản lề",
    "ray âm",
    "ray trượt",
    "cnc",
    "nesting",
    "sketchup",
    "3ds max",
    "3dsmax",
    "corona",
    "autocad",
    "mặt bằng",
    "mặt đứng",
    "mặt cắt",
    "bổ kỹ thuật",
    "bản vẽ",
    "tủ bếp",
    "tủ áo",
    "kệ tivi",
    "kệ tv",
    "vách ốp",
    "lam sóng",
    "phụ kiện",
    "an cường",
    "hafele",
    "eurogold",
    "blum",
    "cộng dồn",
    "dung sai",
    "lọt lòng",
    "phủ bì",
    "render",
)

_MM_DIMENSION_RE = re.compile(r"\b\d{2,4}\s*mm\b", re.IGNORECASE)


@dataclass(frozen=True)
class PolicyDecision:
    lane: ExecutionLane
    agent_name: str
    context_mode: Literal["compact", "full"]
    use_playbooks: bool
    reason: str


def normalize_execution_mode(mode: str) -> ExecutionMode:
    m = (mode or "auto").strip().lower()
    if m in ("fast", "fast_ops"):
        return "fast"
    if m in ("cnc", "heavy", "heavy_cnc"):
        return "cnc"
    return "auto"


def classify_execution_lane(
    text: str,
    intent: str = "general",
    mode_override: str = "auto",
) -> PolicyDecision:
    """Route a message into fast_ops, heavy_cnc, or sandbox_skill."""
    mode = normalize_execution_mode(mode_override)

    if intent == "create_skill":
        return PolicyDecision(
            lane="sandbox_skill",
            agent_name="skill_builder",
            context_mode="compact",
            use_playbooks=False,
            reason="Tạo/kiểm định Skill trong sandbox AST an toàn",
        )

    if intent in _HEAVY_INTENTS:
        return PolicyDecision(
            lane="heavy_cnc",
            agent_name="orchestrator",
            context_mode="full",
            use_playbooks=True,
            reason=f"Tác vụ chuyên môn 3D/CNC ({intent})",
        )

    if mode == "fast":
        return PolicyDecision(
            lane="fast_ops",
            agent_name="fast_guardrail",
            context_mode="compact",
            use_playbooks=False,
            reason="Chế độ thủ công /mode fast (1-turn tiết kiệm quota)",
        )

    if mode == "cnc":
        return PolicyDecision(
            lane="heavy_cnc",
            agent_name="orchestrator",
            context_mode="full",
            use_playbooks=True,
            reason="Chế độ thủ công /mode cnc (đầy đủ trí nhớ + Playbooks)",
        )

    # Auto mode: escalate to heavy_cnc only when technical interior/CNC signals appear
    low = (text or "").lower()
    if _MM_DIMENSION_RE.search(text or "") or any(kw in low for kw in _HEAVY_CNC_KEYWORDS):
        return PolicyDecision(
            lane="heavy_cnc",
            agent_name="orchestrator",
            context_mode="full",
            use_playbooks=True,
            reason="Phát hiện từ khóa/thông số kỹ thuật nội thất CNC",
        )

    return PolicyDecision(
        lane="fast_ops",
        agent_name="fast_guardrail",
        context_mode="compact",
        use_playbooks=False,
        reason="Tác vụ trợ lý cá nhân / hội thoại nhẹ (1-turn, context gọn)",
    )
