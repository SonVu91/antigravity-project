"""Tests for Anti-Hallucination Real-Data Grounding, Supervisor Tier & 3rd Telegram Bot."""
from __future__ import annotations

from pathlib import Path

import pytest

from agents.debate_engine import DualBotMessenger
from agents.llm_router import FreeProviderSlot, UnifiedLLMRouter
from agents.orchestrator import Orchestrator
from agents.workspace_tools import (
    detect_ungrounded_claims,
    query_real_projects,
    strip_accents,
)
from config.execution_policy import classify_execution_lane
from memory.db import MemoryStore


def test_bep_query_never_routes_to_fast_ops():
    # Exact regression from screenshot: "tập trung cho anh vào bếp"
    d = classify_execution_lane("tập trung cho anh vào bếp", intent="general", mode_override="auto")
    assert d.lane == "heavy_cnc"
    assert d.context_mode == "full"

    d2 = classify_execution_lane("lọc các dự án mới nhất trong D:\\2026", intent="general", mode_override="auto")
    assert d2.lane == "heavy_cnc"


def test_real_project_query_matches_vietnamese_filenames_newest_first(tmp_path: Path):
    mem = MemoryStore(tmp_path / "grounding.db")
    assert strip_accents("Bếp nhà anh Hùng") == "bep nha anh hung"

    # Seed 3 real .skp files with distinct mtimes (no accents in filenames, like Windows)
    mem.upsert_skp_catalog(
        file_path=r"D:\2026\Anh_Kien\Bep_Anh_Kien.skp",
        file_name="Bep_Anh_Kien.skp",
        project_name="Anh_Kien",
        source_group="portfolio",
        size_bytes=12_000_000,
        mtime=1700000100.0,
    )
    mem.upsert_skp_catalog(
        file_path=r"D:\2026\Chi_Lan\Tu_Bep_Chi_Lan.skp",
        file_name="Tu_Bep_Chi_Lan.skp",
        project_name="Chi_Lan",
        source_group="portfolio",
        size_bytes=18_000_000,
        mtime=1700000900.0,  # Newer!
    )
    mem.upsert_skp_catalog(
        file_path=r"D:\2026\Anh_Nam\Phong_Ngu_Master.skp",
        file_name="Phong_Ngu_Master.skp",
        project_name="Anh_Nam",
        source_group="portfolio",
        size_bytes=9_000_000,
        mtime=1700001500.0,
    )

    ev = query_real_projects(mem, "tập trung cho anh vào bếp")
    assert ev["has_matches"] is True
    names = [s["file_name"] for s in ev["matched_skp"]]
    assert names == ["Tu_Bep_Chi_Lan.skp", "Bep_Anh_Kien.skp"]  # Newest first, excludes Phong_Ngu_Master
    assert len(ev["unlearned_skp"]) == 2


def test_anti_hallucination_guard_catches_fake_vinhomes_and_quan7(tmp_path: Path):
    mem = MemoryStore(tmp_path / "guard.db")
    mem.upsert_skp_catalog(
        file_path=r"D:\2026\Chi_Lan\Tu_Bep_Chi_Lan.skp",
        file_name="Tu_Bep_Chi_Lan.skp",
        project_name="Chi_Lan",
        source_group="portfolio",
        size_bytes=15_000_000,
        mtime=1700000900.0,
    )
    ev = query_real_projects(mem, "tập trung cho anh vào bếp")

    fake_reply = (
        "Dự án mới nhất (Bếp căn hộ A - Vinhomes): Cánh Acrylic An Cường.\n"
        "Dự án kế tiếp (Bếp nhà phố B - Quận 7): Melamine vân gỗ."
    )
    violations = detect_ungrounded_claims(fake_reply, ev)
    assert len(violations) >= 2

    honest_reply = "Tìm thấy 1 file bếp thật mới nhất: Tu_Bep_Chi_Lan.skp (dự án Chi_Lan, chưa mở đọc bên trong)."
    assert detect_ungrounded_claims(honest_reply, ev) == []


@pytest.mark.asyncio
async def test_supervisor_query_blocks_hallucination_and_returns_real_data(tmp_path: Path):
    mem = MemoryStore(tmp_path / "sup_orch.db")
    mem.upsert_skp_catalog(
        file_path=r"D:\2026\Chi_Lan\Tu_Bep_Chi_Lan.skp",
        file_name="Tu_Bep_Chi_Lan.skp",
        project_name="Chi_Lan",
        source_group="portfolio",
        size_bytes=15_000_000,
        mtime=1700000900.0,
    )

    router = UnifiedLLMRouter()
    router.free_pool = [
        FreeProviderSlot("gemini_free", "https://g", "k1", "gemini-2.5-flash", "gemini-2.5-flash", "gemini-2.5-flash", True)
    ]
    router.supervisor_slot = FreeProviderSlot(
        "supervisor_gemini_free", "https://g", "k1", "gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.5-pro", True
    )

    # Simulate a misbehaving LLM trying to hallucinate Vinhomes & Quận 7
    async def hallucinating_chat(*args, **kwargs):
        return "Dự án mới nhất (Bếp căn hộ A - Vinhomes) và Bếp nhà phố B - Quận 7."

    router.chat_text = hallucinating_chat  # type: ignore[method-assign]

    orch = Orchestrator(memory=mem, router=router)
    assert orch.detect_autonomous_intent("tập trung cho anh vào bếp") == "project_analysis"

    res = await orch.handle_supervisor_query("tập trung cho anh vào bếp", chat_id="c1")
    assert res["grounded_fallback_used"] is True
    assert len(res["violations"]) >= 2
    assert "Vinhomes" not in res["reply"]
    assert "Tu_Bep_Chi_Lan.skp" in res["reply"]
    assert len(res["unlearned_skp"]) == 1


def test_supervisor_router_tier_and_fallback_and_3rd_bot():
    router = UnifiedLLMRouter()
    router.supervisor_slot = FreeProviderSlot(
        "supervisor_gemini_free", "https://g", "k1", "gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.5-pro", True
    )
    router.free_pool = [
        FreeProviderSlot("groq_free", "https://q", "k2", "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b", False)
    ]

    # Supervisor tier picks supervisor_slot first
    s1 = router.pick_free_slot(tier="supervisor", need_vision=False)
    assert s1 is not None and s1.name == "supervisor_gemini_free"

    # On rate-limit, automatically falls back to free_pool (0 cost)
    router.mark_slot_rate_limited("supervisor_gemini_free", cooldown_seconds=60.0)
    s2 = router.pick_free_slot(tier="supervisor", need_vision=False)
    assert s2 is not None and s2.name == "groq_free"

    # 3rd Supervisor Bot in DualBotMessenger
    m = DualBotMessenger()
    m.maker_token = "tok_maker"
    m.supervisor_token = ""
    assert m.has_dedicated_supervisor_bot() is False
    m.supervisor_token = "tok_supervisor_3rd"
    assert m.has_dedicated_supervisor_bot() is True


@pytest.mark.asyncio
async def test_lan_supervisor_persona_and_auto_dispatch_study(tmp_path: Path):
    mem = MemoryStore(tmp_path / "lan_dispatch.db")
    router = UnifiedLLMRouter()
    router.free_pool = []
    router.supervisor_slot = None
    orch = Orchestrator(memory=mem, router=router)

    # Exact user messages that previously failed:
    assert orch.detect_addressed_persona("Lan quản lý đốc thúc 2 em là việc") == "supervisor"
    assert orch.detect_addressed_persona("Quản lý check 2 em mộc mai cho anh. Thúc 2 em tiếp tục làm việc") == "supervisor"
    assert orch.detect_addressed_persona("Lan ơi kiểm tra tiến độ") == "supervisor"

    assert orch.detect_autonomous_intent("Lan quản lý đốc thúc 2 em là việc") == "supervisor_dispatch"
    assert orch.detect_autonomous_intent("Quản lý check 2 em mộc mai cho anh. Thúc 2 em tiếp tục làm việc") == "supervisor_dispatch"
    assert orch.detect_autonomous_intent("tiếp tục công việc học và đúc kết tiêu chuẩn kỹ thuật") == "supervisor_dispatch"

    # When study_queue is empty, Lan auto-selects missing CNC standard and enqueues it
    res = await orch.handle_supervisor_dispatch_study(
        "Lan quản lý đốc thúc 2 em làm việc",
        chat_id="grp1",
        auto_start=False,
    )
    assert res["ok"] is True
    assert res["action"] == "auto_enqueued_and_started"
    assert res["study_id"] > 0
    assert "Tủ bếp" in res["topic"]
    assert len(mem.list_study_queue()) == 1

