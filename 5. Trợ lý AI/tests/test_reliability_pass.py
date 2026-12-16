"""Regression tests for the reliability pass: confirm-buttons really execute, shared smart routing, title derivation."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agents.orchestrator import Orchestrator
from agents.telegram_bot import InteriorTelegramBot
from agents.vi_intent import classify_tier1_instant, classify_vietnamese_intent
from memory.db import MemoryStore


def _bot(tmp_path: Path) -> InteriorTelegramBot:
    mem = MemoryStore(db_path=tmp_path / "sqlite" / "t.db")
    return InteriorTelegramBot(Orchestrator(memory=mem))


def _fake_update() -> SimpleNamespace:
    msg = SimpleNamespace(reply_text=AsyncMock())
    return SimpleNamespace(message=msg, effective_chat=SimpleNamespace(id=42), effective_user=SimpleNamespace(id=1))


def _fake_query() -> SimpleNamespace:
    return SimpleNamespace(
        edit_message_text=AsyncMock(),
        message=SimpleNamespace(reply_text=AsyncMock(), reply_photo=AsyncMock()),
    )


def test_long_messages_are_not_hijacked_as_commands() -> None:
    long_msg = "dừng lại ở khe hở cánh 2mm rồi tính tiếp phần lọt lòng cho tủ áo 4 buồng, sau đó kiểm tra tiến độ ván 17mm"
    assert classify_tier1_instant(long_msg) is None
    assert classify_tier1_instant("dung lai") is not None


@pytest.mark.asyncio
async def test_long_messages_skip_llm_tier() -> None:
    class Boom:
        def has_valid_cloud_key(self) -> bool:
            raise AssertionError("LLM must not be consulted for long technical messages")

    dec = await classify_vietnamese_intent("x" * 300, router=Boom())
    assert dec.intent == "chat"


def test_report_title_derivation_is_readable(tmp_path: Path) -> None:
    pdf = tmp_path / "05_quy_chuan_san_xuat_cnc_tu_bep_chu_l_chu_i_100.pdf"
    pdf.write_bytes(b"%PDF")
    md = pdf.with_suffix(".md")
    # Companion .md H1 wins (proper Vietnamese)
    md.write_text("# Quy chuẩn sản xuất CNC Tủ bếp chữ L & chữ I\n\nnội dung", encoding="utf-8")
    assert MemoryStore._derive_report_title(pdf, md) == "Quy chuẩn sản xuất CNC Tủ bếp chữ L & chữ I"
    # Fallback: cleaned stem, no junk like 'Ok C C Em H C'
    md.unlink()
    t = MemoryStore._derive_report_title(pdf, md)
    assert t == "Quy chuan san xuat cnc tu bep chu l chu i"
    assert MemoryStore._derive_report_title(tmp_path / "20261215_2000_cad_max_lo_1_100.pdf", md) == "Cad max lo 1"


@pytest.mark.asyncio
async def test_smart_intent_asks_confirmation_for_heavy_action(tmp_path: Path) -> None:
    bot = _bot(tmp_path)
    upd = _fake_update()
    handled = await bot._apply_smart_intent(upd, None, "hoc sau cad max", "42")
    assert handled is True
    kwargs = upd.message.reply_text.await_args.kwargs
    assert kwargs.get("reply_markup") is not None
    assert len(bot._pending_vi_intents) == 1
    assert next(iter(bot._pending_vi_intents.values()))["intent"] == "learn_cad_max"


@pytest.mark.asyncio
async def test_smart_intent_runs_safe_read_commands_immediately(tmp_path: Path) -> None:
    bot = _bot(tmp_path)
    bot.cmd_reports = AsyncMock()  # type: ignore[method-assign]
    upd = _fake_update()
    # context=None must work (voice notes / group flow have no PTB context) -> shim provides .args
    assert await bot._apply_smart_intent(upd, None, "xem bc cho duyet", "42") is True
    bot.cmd_reports.assert_awaited_once()
    # Plain chat is NOT swallowed
    assert await bot._apply_smart_intent(upd, None, "tủ bếp chữ L nên sâu bao nhiêu", "42") is False


@pytest.mark.asyncio
async def test_pending_confirmations_are_capped(tmp_path: Path) -> None:
    bot = _bot(tmp_path)
    dec = SimpleNamespace(intent="stop_task", normalized_text="dung lai", summary_vi="x")
    for _ in range(80):
        bot._remember_pending_intent(dec, "1")
    assert len(bot._pending_vi_intents) == bot._MAX_PENDING_VI_INTENTS


@pytest.mark.asyncio
async def test_confirm_learn_skp_really_launches_batch(tmp_path: Path) -> None:
    bot = _bot(tmp_path)
    target = {"file_path": "D:\\x.skp", "project_name": "P", "file_name": "x.skp", "source_group": "portfolio"}
    bot.orchestrator.memory.list_skp_catalog = lambda **kw: [target]  # type: ignore[method-assign]
    bot.orchestrator.memory.get_skp_catalog_stats = lambda: {"total": 1}  # type: ignore[method-assign]
    launched: list = []
    bot._launch_skp_batch = lambda targets, chat: launched.append((targets, chat))  # type: ignore[method-assign]
    q = _fake_query()
    await bot._execute_confirmed_intent(q, "learn_skp", "hoc sau skp", "42")
    assert launched and launched[0][0] == [target]
    assert "x.skp" in q.edit_message_text.await_args.args[0]


@pytest.mark.asyncio
async def test_confirm_learn_portfolio_requires_real_path(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PORTFOLIO_ARCHIVE_DIR", raising=False)
    bot = _bot(tmp_path)
    q = _fake_query()
    await bot._execute_confirmed_intent(q, "learn_portfolio", "quet kho du an", "42")
    assert "đường dẫn" in q.edit_message_text.await_args.args[0]  # asks for a path instead of claiming success


@pytest.mark.asyncio
async def test_confirm_unknown_intent_never_claims_to_have_run(tmp_path: Path) -> None:
    bot = _bot(tmp_path)
    q = _fake_query()
    await bot._execute_confirmed_intent(q, "something_new", "x", "42")
    msg = q.edit_message_text.await_args.args[0]
    assert "chưa có thao tác tự động" in msg


@pytest.mark.asyncio
async def test_reports_summary_table_has_approve_all_revise_all_and_all_numbers(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MEMORY_DIR", str(tmp_path))
    bot = _bot(tmp_path)
    for i in range(1, 10):
        pdf = tmp_path / f"0{i}_report.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        bot.orchestrator.memory.upsert_report(
            title=f"Báo cáo #{i}",
            pdf_path=str(pdf),
            md_path="",
            summary=f"Tóm tắt #{i}",
            status="pending_review",
        )
    upd = _fake_update()
    await bot._send_reports_inbox(upd, "42", via_private=True)
    text = upd.message.reply_text.await_args.args[0]
    kb = upd.message.reply_text.await_args.kwargs["reply_markup"]
    all_callbacks = [btn.callback_data for row in kb.inline_keyboard for btn in row]

    assert "#9" in text
    assert "rpt_approve_all:all" in all_callbacks
    assert "rpt_revise_all:all" in all_callbacks
    for i in range(1, 10):
        assert f"rpt_view:{i}" in all_callbacks


def test_lan_summary_reports_phrase_hits_view_reports() -> None:
    dec = classify_tier1_instant("Lan ơi cho anh xem bảng tổng hợp báo cáo để duyệt")
    assert dec is not None
    assert dec.intent == "view_reports"
    assert dec.needs_confirm is False


@pytest.mark.asyncio
async def test_lan_autopilot_recovers_stale_running_and_respects_pause_resume(tmp_path: Path) -> None:
    mem = MemoryStore(db_path=tmp_path / "sqlite" / "t.db")
    orch = Orchestrator(memory=mem)
    sid = mem.enqueue_study_topic("Chuyên đề test tủ áo", [])
    mem.update_study_item(sid, status="running")

    # Stale 'running' item is recovered to 'queued' when debate isn't actually active
    assert orch.recover_stale_running_study_items() == 1
    assert mem.list_study_queue()[0]["status"] == "queued"

    # Pause disables autopilot
    p = orch.pause_all_work("Anh bảo tạm dừng")
    assert p["auto_pilot_enabled"] is False
    tick_paused = await orch.run_lan_autopilot_tick()
    assert tick_paused["action"] == "paused_by_boss"

    # Preempt puts Boss's new topic at priority #0
    orch.debate.start_queue_background = lambda chat_id=None: True  # type: ignore[method-assign]
    pre = orch.preempt_with_boss_study("Việc gấp của Sếp", [])
    assert pre["ok"] is True
    assert orch.auto_pilot_enabled is True
    assert orch.debate._priority_study_ids[0] == pre["study_id"]
