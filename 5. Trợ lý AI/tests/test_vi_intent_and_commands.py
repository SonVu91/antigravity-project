"""Tests for Vietnamese command catalog, slang/voice normalization, 2-tier intent router, and /api/commands."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from agents.orchestrator import Orchestrator
from agents.vi_intent import (
    VI_COMMAND_CATALOG,
    classify_tier1_instant,
    classify_vietnamese_intent,
    format_vietnamese_command_guide,
    normalize_vietnamese_input,
)
from main import app
from memory.db import MemoryStore


def test_command_catalog_meets_telegram_spec() -> None:
    assert 10 <= len(VI_COMMAND_CATALOG) <= 20
    seen = set()
    for cmd, desc, grp in VI_COMMAND_CATALOG:
        assert re.fullmatch(r"[a-z0-9_]{1,32}", cmd), f"Invalid Telegram command: {cmd}"
        assert 5 <= len(desc) <= 256, f"Invalid description length for /{cmd}"
        assert grp.strip()
        assert cmd not in seen
        seen.add(cmd)
    guide = format_vietnamese_command_guide()
    assert "/reports" in guide
    assert "/learn_cad_max" in guide
    assert "tb" in guide


def test_vietnamese_slang_and_voice_typo_normalization() -> None:
    assert "tủ bếp" in normalize_vietnamese_input("dựng tb 2m4 kt").lower()
    assert "kịch trần" in normalize_vietnamese_input("dựng tb 2m4 kt").lower()
    assert "tủ áo" in normalize_vietnamese_input("ve ta 4 buong").lower()
    assert "báo cáo" in normalize_vietnamese_input("xem bc hom nay").lower()
    assert "cho đến khi đúng" in normalize_vietnamese_input("kiểm tra lại ai là đúng").lower()
    # Must not corrupt Windows paths
    p = normalize_vietnamese_input(r"quét thư mục D:\2026\tb\ta cho anh")
    assert r"D:\2026\tb\ta" in p


def test_tier1_accent_free_and_slang_routing() -> None:
    d_rpt = classify_tier1_instant("xem bc cho duyet")
    assert d_rpt is not None and d_rpt.intent == "view_reports" and d_rpt.needs_confirm is False

    d_prog = classify_tier1_instant("2 em lam den dau roi")
    assert d_prog is not None and d_prog.intent == "progress_report" and d_prog.needs_confirm is False

    d_stop = classify_tier1_instant("dung lai di em")
    assert d_stop is not None and d_stop.intent == "stop_task" and d_stop.needs_confirm is False

    d_resume = classify_tier1_instant("bat dau lai tat ca di em")
    assert d_resume is not None and d_resume.intent == "resume_all" and d_resume.needs_confirm is False

    d_cad = classify_tier1_instant("hoc sau cad va 3ds max")
    assert d_cad is not None and d_cad.intent == "learn_cad_max" and d_cad.needs_confirm is True


def test_orchestrator_detect_autonomous_intent_accent_free(tmp_path) -> None:
    mem = MemoryStore(db_path=tmp_path / "t.db")
    orch = Orchestrator(memory=mem)
    assert orch.detect_autonomous_intent("xem bc cho duyet") == "view_reports"
    assert orch.detect_autonomous_intent("kiem tra td hom nay") == "progress_report"
    assert orch.detect_autonomous_intent("chot van 17mm khe 2mm") == "boss_lock"
    assert orch.detect_autonomous_intent("dung tb 2m4") == "build_3d"
    assert orch.detect_autonomous_intent("hoc sau cad max") == "deep_learn_cad_max"


@pytest.mark.asyncio
async def test_tier2_llm_intent_router_confidence_gating() -> None:
    class FakeRouter:
        """Mirrors the REAL UnifiedLLMRouter interface (chat_text with agent_name/system_prompt/user_prompt)."""

        def has_valid_cloud_key(self) -> bool:
            return True

        async def is_ollama_online(self) -> bool:
            return False

        async def chat_text(self, agent_name: str, system_prompt: str, user_prompt: str, **kwargs) -> str:
            assert agent_name == "zalo_watcher"
            return '{"intent": "learn_cad_max", "confidence": 0.72, "summary_vi": "Chạy học sâu các file CAD & 3ds Max mới"}'

    dec = await classify_vietnamese_intent(
        "làm luôn mấy file 2026 kia đi em",
        router=FakeRouter(),
        recent_history=[{"role": "user", "content": "anh mới thêm file dwg và max vào D:\\2026"}],
    )
    assert dec.tier == "tier2"
    assert dec.intent == "learn_cad_max"
    assert dec.needs_confirm is True
    assert dec.confidence == pytest.approx(0.72)


@pytest.mark.asyncio
async def test_classify_intent_smart_works_with_real_memory_store(tmp_path) -> None:
    """Regression: classify_intent_smart must not crash on a real MemoryStore (offline router -> chat)."""
    mem = MemoryStore(db_path=tmp_path / "t.db")
    orch = Orchestrator(memory=mem)
    mem.add_chat_message("c1", "user", "chào em")
    dec = await orch.classify_intent_smart("anh muốn xem mẫu tủ bếp đẹp", chat_id="c1")
    assert dec.intent in {"chat", "project_analysis", "help"}
    # Tier-1 hit still works through the same entrypoint
    dec2 = await orch.classify_intent_smart("xem bc cho duyet", chat_id="c1")
    assert dec2.intent == "view_reports"


def test_api_commands_endpoint() -> None:
    client = TestClient(app)
    r = client.get("/api/commands")
    assert r.status_code == 200
    data = r.json()
    assert len(data["primary"]) == len(VI_COMMAND_CATALOG)
    assert data["primary"][0]["command"] == "/reports"
