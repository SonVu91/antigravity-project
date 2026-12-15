"""Tests for Zero-Cost Free-Tier Cloud Pool, YouTube Harvester, Vietnamese PDF, and Dual-Bot 100/100 Debate."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from agents.debate_engine import DebateEngine, DualBotMessenger
from agents.knowledge_harvester import extract_youtube_id, generate_vietnamese_pdf
from agents.llm_router import FreeProviderSlot, UnifiedLLMRouter
from agents.standard_critic import StandardCritic
from memory.db import MemoryStore


def test_free_tier_pool_rotates_on_rate_limit():
    router = UnifiedLLMRouter()
    router.free_pool = [
        FreeProviderSlot("gemini_free", "https://g", "k1", "gemini-2.5-flash", "gemini-2.5-flash", "gemini-2.5-flash", True),
        FreeProviderSlot("groq_free", "https://q", "k2", "llama-3.3-70b-versatile", "llama-3.1-8b-instant", "llama-3.3-70b-versatile", False),
        FreeProviderSlot("openrouter_free", "https://o", "k3", "gemma:free", "gemma:free", "gemma:free", True),
    ]
    router.mark_slot_rate_limited("gemini_free", cooldown_seconds=60.0)

    # Text request skips cooled-down gemini_free -> picks groq_free or openrouter_free
    slot_text = router.pick_free_slot(tier="smart", need_vision=False)
    assert slot_text is not None
    assert slot_text.name != "gemini_free"

    # Vision request skips groq_free (no vision) & cooled-down gemini_free -> picks openrouter_free
    slot_vis = router.pick_free_slot(tier="vision", need_vision=True)
    assert slot_vis is not None
    assert slot_vis.name == "openrouter_free"


def test_youtube_id_extraction_and_vietnamese_pdf(tmp_path: Path):
    assert extract_youtube_id("https://www.youtube.com/watch?v=t1OH8VJPAjE") == "t1OH8VJPAjE"
    assert extract_youtube_id("https://youtu.be/t1OH8VJPAjE") == "t1OH8VJPAjE"

    pdf_out = generate_vietnamese_pdf(
        title="Quy chuẩn Tủ bếp SketchUp & CNC",
        summary="Tài liệu đã được chấm chéo 100/100 bởi Tino & Đồng Đồng.",
        sections=[{"heading": "Thông số ván", "body": "Ván MDF lõi xanh An Cường 17/18mm, khe hở cánh 2-3mm."}],
        open_decisions=["Chốt ván 17 hay 18mm theo xưởng", "Chốt phào 50 hay >=60mm"],
        score=100,
        output_path=tmp_path / "tu_bep_100.pdf",
    )
    assert pdf_out.exists()
    assert pdf_out.stat().st_size > 2000


@pytest.mark.asyncio
async def test_dual_bot_debate_converges_to_100_and_boss_lock_in(tmp_path: Path):
    mem = MemoryStore(tmp_path / "test.db")
    router = UnifiedLLMRouter()
    router.free_pool = []  # Offline deterministic mode

    std_copy = tmp_path / "furniture_standards.json"
    shutil.copy(Path(__file__).resolve().parent.parent / "config" / "furniture_standards.json", std_copy)
    critic = StandardCritic(standards_path=std_copy)

    messenger = DualBotMessenger()
    messenger.maker_token = ""
    messenger.critic_token = ""

    engine = DebateEngine(memory=mem, router=router, critic_standards=critic, messenger=messenger)

    sid = mem.enqueue_study_topic("Quy trình vẽ tủ áo cánh mở SketchUp")
    results = await engine.process_queue()

    assert len(results) == 1
    res = results[0]
    assert res["status"] == "completed"
    assert res["score"] == 100
    assert res["rounds"] == 2
    assert Path(res["pdf_path"]).exists()
    assert len(messenger.transcript_log) >= 5  # Maker + Critic back-and-forth turns
    assert len(mem.list_open_decisions("open")) >= 2

    # Boss replies in group to lock open decisions
    lock_res = engine.apply_boss_decisions("Chốt ván 17, hở cánh 2mm, phào 60mm")
    assert lock_res["ok"] is True
    assert "standard_carcass=17mm" in lock_res["updated_standards"]
    assert "door_gap=2.0mm" in lock_res["updated_standards"]
    assert len(mem.list_open_decisions("open")) == 0
    assert len(mem.list_user_rules()) >= 1


def test_report_section_normalizes_aliases_and_rejects_empty_pdf(tmp_path: Path):
    from agents.debate_engine import MakerDraft, ReportSection, validate_draft_completeness

    # LLM returns 'title'/'content' instead of 'heading'/'body' -> must normalize cleanly!
    sec = ReportSection.model_validate(
        {"title": "Quy chuẩn tủ bếp dưới", "content": "Cao 820mm, sâu 600mm, ván MDF lõi xanh An Cường 17/18mm."}
    )
    assert sec.heading == "Quy chuẩn tủ bếp dưới"
    assert "820mm" in sec.body

    # Empty section body must be rejected by PDF generator
    with pytest.raises(ValueError):
        generate_vietnamese_pdf(
            title="Test Empty",
            summary="Test",
            sections=[{"heading": "Mục 1", "body": ""}],
            open_decisions=[],
            score=100,
            output_path=tmp_path / "bad.pdf",
        )

    # Shallow draft must be caught by completeness gate
    shallow = MakerDraft(title="Test", summary="Short", sections=[sec])
    assert len(validate_draft_completeness(shallow)) >= 1
