"""Tests for:
1. Supervisor 404/429 smooth fallback + 30-min anti-spam quota alert callback
2. Reports table, existing PDF sync, Markdown emission & 1-tap approval status updates
3. Lan Dual-Mode (Workspace Grounded vs General Gemini Q&A) + Progress Report intent
"""
from __future__ import annotations

from pathlib import Path

import pytest

from agents.llm_router import FreeProviderSlot, UnifiedLLMRouter
from agents.orchestrator import Orchestrator
from memory.db import MemoryStore


@pytest.mark.asyncio
async def test_quota_alert_throttles_30_min_and_tracks_status():
    router = UnifiedLLMRouter()
    router.supervisor_slot = FreeProviderSlot(
        "supervisor_gemini_free", "https://g", "k1", "gemini-3.1-pro-preview", "gemini-3.1-flash-lite", "gemini-3.1-pro-preview", True
    )
    router.free_pool = [
        FreeProviderSlot("gemini_free", "https://g", "k1", "gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-3-flash-preview", True)
    ]

    alerts: list[dict] = []

    async def on_alert(ev: dict) -> None:
        alerts.append(ev)

    router.set_quota_alert_callback(on_alert)

    # First 429 fires alert immediately
    await router._emit_quota_alert("supervisor_gemini_free", "gemini-3.1-pro-preview", "429", "gemini_free (gemini-3-flash-preview)")
    assert len(alerts) == 1
    assert alerts[0]["error_code"] == "429"
    assert alerts[0]["model"] == "gemini-3.1-pro-preview"

    # Immediate second 429 for same model is throttled (anti-spam 30 min)
    await router._emit_quota_alert("supervisor_gemini_free", "gemini-3.1-pro-preview", "429", "gemini_free (gemini-3-flash-preview)")
    assert len(alerts) == 1

    # Quota status reflects cooldown cleanly
    router.mark_slot_rate_limited("supervisor_gemini_free", cooldown_seconds=1800.0)
    st = router.get_quota_status()
    assert st["supervisor"]["limited"] is True
    assert st["supervisor"]["cooldown_remaining_sec"] > 1700


def test_reports_table_sync_existing_pdfs_and_approval_lifecycle(tmp_path: Path):
    mem = MemoryStore(tmp_path / "reports.db")
    docs_dir = tmp_path / "standards_docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    pdf1 = docs_dir / "20261215_tu_bep_cnc_100.pdf"
    pdf1.write_bytes(b"%PDF-1.4 dummy content")

    imported = mem.sync_existing_pdf_reports(docs_dir)
    assert imported == 1
    # Running sync again is idempotent
    assert mem.sync_existing_pdf_reports(docs_dir) == 0

    reports = mem.list_reports()
    assert len(reports) == 1
    rid = reports[0]["id"]
    assert reports[0]["status"] == "pending_review"

    assert mem.update_report_status(rid, "approved", "Sếp duyệt 1-chạm") is True
    updated = mem.get_report(rid)
    assert updated is not None
    assert updated["status"] == "approved"
    assert updated["reviewed_at"] is not None


@pytest.mark.asyncio
async def test_lan_progress_report_and_general_gemini_dual_mode(tmp_path: Path):
    mem = MemoryStore(tmp_path / "lan_modes.db")
    router = UnifiedLLMRouter()
    router.free_pool = [
        FreeProviderSlot("gemini_free", "https://g", "k1", "gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-3-flash-preview", True)
    ]
    router.supervisor_slot = None

    captured_prompts: list[str] = []

    async def fake_chat_text(agent_name, system_prompt, user_prompt, image_paths=None, max_retries=3):
        captured_prompts.append(system_prompt)
        return f"Em Lan đã trả lời cho: {user_prompt}"

    router.chat_text = fake_chat_text  # type: ignore[method-assign]
    orch = Orchestrator(memory=mem, router=router)

    # 1. Progress report intent & view_reports intent
    assert orch.detect_autonomous_intent("2 em làm việc đến đâu rồi lan") == "progress_report"
    assert orch.detect_autonomous_intent("tốc độ học của các em như thế nào") == "progress_report"
    assert orch.detect_autonomous_intent("cho anh xem báo cáo chờ duyệt") == "view_reports"

    prog = await orch.handle_supervisor_progress_report("2 em làm việc đến đâu rồi lan", chat_id="dm1")
    assert prog["mode"] == "progress_report"
    assert "BÁO CÁO TIẾN ĐỘ THẬT" in prog["snapshot"]
    assert "=== DỮ LIỆU THẬT ĐÃ TRUY VẤN" not in captured_prompts[-1]

    # 2. General off-topic real-world question -> General Gemini mode (NO D:\2026 folder dump!)
    gen = await orch.handle_supervisor_query("So sánh ưu nhược điểm gỗ MDF An Cường và gỗ Minh Long giúp anh", chat_id="dm1")
    assert gen["mode"] == "general_gemini"
    assert gen["evidence"] is None
    assert "KHÔNG tự ý nhắc đến thư mục" in captured_prompts[-1]

    # 3. Internal workspace query -> Strict Grounded mode
    ws = await orch.handle_supervisor_query("Lọc các dự án tủ bếp mới nhất trong D:\\2026", chat_id="dm1")
    assert ws["mode"] == "workspace_grounded"
    assert ws["evidence"] is not None
    assert "DỮ LIỆU THẬT ĐÃ TRUY VẤN" in captured_prompts[-1]
