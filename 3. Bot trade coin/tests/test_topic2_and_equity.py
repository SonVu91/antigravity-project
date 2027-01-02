"""Kiểm thử biểu đồ Equity Curve và toàn bộ handler Topic 2 trên SQLite async thật."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import select
from telegram.error import BadRequest

from config.settings import Settings
from src.core.analytics import EquityPoint, ProjectMetrics
from src.core.models import Signal
from src.data.ws_watchdog import WsWatchdog
from src.database.db_session import (
    create_async_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from src.database.orm_models import LedgerEvent, Project, SignalRecord, Trade
from src.database.project_repo import get_project
from src.execution.armed_manager import ArmedManager
from src.execution.execution_router import ExecutionRouter, RoutingDecision
from src.execution.news_guard import NewsGuard
from src.execution.paper_cex import PaperCex
from src.telegram_ui import formatters as fm
from src.telegram_ui.bot_handlers import BotHandlers
from src.telegram_ui.topic2_handlers import (
    Topic2Handlers,
    format_paper_tick_notifications,
)
from src.visualizer.chart_renderer import render_equity_curve_chart


def _make_settings(run_mode: str = "PAPER") -> Settings:
    return Settings(
        run_mode=run_mode,
        telegram_bot_token="123456:TESTTOKEN",
        telegram_chat_id="-100123456",
        telegram_topic_lookup_id=10,
        telegram_topic_admin_id=20,
        allowed_user_ids="111",
    )


def _make_update_and_ctx(args: list[str] | None = None, *, cb_data: str | None = None):
    msg = SimpleNamespace(
        reply_text=AsyncMock(),
        reply_photo=AsyncMock(),
        edit_text=AsyncMock(),
        message_thread_id=20,
        chat_id=-100123456,
    )
    callback_query = None
    if cb_data is not None:
        callback_query = SimpleNamespace(
            data=cb_data,
            message=msg,
            answer=AsyncMock(),
        )
    update = SimpleNamespace(
        effective_user=SimpleNamespace(id=111),
        effective_chat=SimpleNamespace(id=-100123456, type="supergroup"),
        effective_message=msg,
        callback_query=callback_query,
    )
    ctx = SimpleNamespace(args=args or [])
    return update, ctx, msg, callback_query


@pytest_asyncio.fixture
async def topic2_env(tmp_path):
    engine = create_async_db_engine(db_path=tmp_path / "test_topic2.db")
    await init_db(engine)
    factory = create_session_factory(engine)
    paper_cex = PaperCex()
    armed_mgr = ArmedManager()
    news_guard = NewsGuard(events=[])
    router = ExecutionRouter(paper_cex, armed_mgr, news_guard, {"watchlist": {}})
    settings = _make_settings("PAPER")

    async def allow_admin(_update, _kind):
        return True

    handlers = Topic2Handlers(
        settings=settings,
        session_factory=factory,
        paper_cex=paper_cex,
        armed_manager=armed_mgr,
        execution_router=router,
        gate_fn=allow_admin,
        news_guard=news_guard,
    )
    yield handlers, factory, armed_mgr, paper_cex, settings, news_guard
    await engine.dispose()


@pytest.mark.asyncio
async def test_render_equity_curve_empty_single_and_multi():
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    metrics_empty = ProjectMetrics(
        total_trades=0,
        wins=0,
        losses=0,
        win_rate_pct=0.0,
        profit_factor=0.0,
        net_pnl_usdt=0.0,
        avg_r=0.0,
        max_drawdown_pct=0.0,
        twr_roi_pct=0.0,
        net_contributions_usdt=1000.0,
        current_equity_usdt=1000.0,
    )
    png_empty = await render_equity_curve_chart("PRJ_EMPTY", [], metrics_empty)
    assert png_empty.startswith(b"\x89PNG")

    single_pt = [EquityPoint(ts=now, equity_usdt=1000.0, twr_index=1.0, drawdown_pct=0.0)]
    png_single = await render_equity_curve_chart("PRJ_ONE", single_pt, metrics_empty)
    assert png_single.startswith(b"\x89PNG")

    multi_pts = [
        EquityPoint(ts=now, equity_usdt=1000.0, twr_index=1.0, drawdown_pct=0.0),
        EquityPoint(ts=now + timedelta(hours=4), equity_usdt=1060.0, twr_index=1.06, drawdown_pct=0.0),
        EquityPoint(ts=now + timedelta(hours=8), equity_usdt=1020.0, twr_index=1.02, drawdown_pct=3.77),
        EquityPoint(ts=now + timedelta(hours=12), equity_usdt=1120.0, twr_index=1.12, drawdown_pct=0.0),
    ]
    metrics_multi = ProjectMetrics(
        total_trades=3,
        wins=2,
        losses=1,
        win_rate_pct=66.7,
        profit_factor=3.5,
        net_pnl_usdt=120.0,
        avg_r=1.1,
        max_drawdown_pct=3.77,
        twr_roi_pct=12.0,
        net_contributions_usdt=1000.0,
        current_equity_usdt=1120.0,
    )
    png_multi = await render_equity_curve_chart("PRJ_MULTI", multi_pts, metrics_multi)
    assert png_multi.startswith(b"\x89PNG")


@pytest.mark.asyncio
async def test_new_project_projects_adjust_and_report(topic2_env):
    handlers, factory, *_ = topic2_env

    # 1. /new_project PRJ_PAPER_1000 1000 -> 750 Spot / 250 Futures
    upd, ctx, msg, _ = _make_update_and_ctx(["PRJ_PAPER_1000", "1000"])
    await handlers.cmd_new_project(upd, ctx)
    msg.reply_text.assert_awaited_once()
    assert "PRJ_PAPER_1000" in msg.reply_text.call_args.args[0]

    async with session_scope(factory) as session:
        proj = await get_project(session, "PRJ_PAPER_1000")
        assert proj is not None
        assert proj.spot_usdt_available == pytest.approx(750.0)
        assert proj.futures_usdt_available == pytest.approx(250.0)

    # 2. /projects -> hiển thị PRJ_PAPER_1000
    upd, ctx, msg, _ = _make_update_and_ctx()
    await handlers.cmd_projects(upd, ctx)
    text = msg.reply_text.call_args.args[0]
    assert "PRJ_PAPER_1000" in text
    assert "750.00" in text
    assert "250.00" in text

    # 3. /adjust_project PRJ_PAPER_1000 topup 200 spot -> Spot lên 950, có LedgerEvent
    upd, ctx, msg, _ = _make_update_and_ctx(["PRJ_PAPER_1000", "topup", "200", "spot"])
    await handlers.cmd_adjust_project(upd, ctx)
    assert "950.00" in msg.reply_text.call_args.args[0]

    async with session_scope(factory) as session:
        proj = await get_project(session, "PRJ_PAPER_1000")
        assert proj is not None
        assert proj.spot_usdt_available == pytest.approx(950.0)
        events = list(
            (
                await session.execute(
                    select(LedgerEvent).where(
                        LedgerEvent.project_id == "PRJ_PAPER_1000",
                        LedgerEvent.note == "telegram_adjust",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(events) == 1
        assert events[0].event_type == "TOPUP"
        assert events[0].amount_usdt == pytest.approx(200.0)

    # 4. /report PRJ_PAPER_1000 -> gửi ảnh PNG và len(caption) <= 950
    upd, ctx, msg, _ = _make_update_and_ctx(["PRJ_PAPER_1000"])
    await handlers.cmd_report(upd, ctx)
    msg.reply_photo.assert_awaited_once()
    png_bytes = msg.reply_photo.call_args.args[0]
    caption = msg.reply_photo.call_args.kwargs["caption"]
    assert png_bytes.startswith(b"\x89PNG")
    assert len(caption) <= 950
    assert "PRJ_PAPER_1000" in caption


@pytest.mark.asyncio
async def test_pause_resume_close_project(topic2_env):
    handlers, factory, *_ = topic2_env

    upd, ctx, _, _ = _make_update_and_ctx(["PRJ_LIFE", "500"])
    await handlers.cmd_new_project(upd, ctx)

    # /pause_project
    upd, ctx, msg, _ = _make_update_and_ctx(["PRJ_LIFE"])
    await handlers.cmd_pause_project(upd, ctx)
    assert "PAUSED" in msg.reply_text.call_args.args[0]

    # /resume_project
    upd, ctx, msg, _ = _make_update_and_ctx(["PRJ_LIFE"])
    await handlers.cmd_resume_project(upd, ctx)
    assert "ACTIVE" in msg.reply_text.call_args.args[0]

    # /close_project lần 1 -> CLOSING
    upd, ctx, msg, _ = _make_update_and_ctx(["PRJ_LIFE"])
    await handlers.cmd_close_project(upd, ctx)
    assert "CLOSING" in msg.reply_text.call_args.args[0]

    # /close_project lần 2 (không còn lệnh mở) -> ARCHIVED
    upd, ctx, msg, _ = _make_update_and_ctx(["PRJ_LIFE"])
    await handlers.cmd_close_project(upd, ctx)
    assert "ARCHIVED" in msg.reply_text.call_args.args[0]

    async with session_scope(factory) as session:
        proj = await get_project(session, "PRJ_LIFE")
        assert proj is not None
        assert proj.status == "ARCHIVED"


@pytest.mark.asyncio
async def test_armed_positions_pnl_and_stop_all(topic2_env):
    handlers, factory, armed_mgr, paper_cex, *_ = topic2_env

    upd, ctx, _, _ = _make_update_and_ctx(["PRJ_STOP", "1000"])
    await handlers.cmd_new_project(upd, ctx)

    # Tạo 1 Signal ARMED, 1 Trade OPEN, 1 Trade CLOSED
    async with session_scope(factory) as session:
        sig = SignalRecord(
            project_id="PRJ_STOP",
            symbol="BTC/USDT",
            timeframe="4h",
            engine="SD",
            side="long",
            mode="SD",
            tp_mode="SINGLE_TP",
            grade="A",
            score=85,
            entry=60000.0,
            sl=58000.0,
            tp2=66000.0,
            net_rr=3.0,
            blended_rr=3.0,
            status="NEW",
        )
        session.add(sig)
        await session.flush()
        sig_id = sig.id
        await armed_mgr.arm_signal(session, "PRJ_STOP", sig_id)

        await paper_cex.open_order(
            session=session,
            project_id="PRJ_STOP",
            symbol="ETH/USDT",
            side="long",
            entry_price=3000.0,
            sl_price=2900.0,
            tp2_price=3300.0,
            qty=0.05,
            risk_usdt=5.0,
            market_type="SPOT",
        )
        closed_trade = Trade(
            project_id="PRJ_STOP",
            symbol="SOL/USDT",
            side="long",
            market_type="SPOT",
            status="CLOSED",
            entry_price=100.0,
            sl_price=95.0,
            tp2_price=115.0,
            target_qty=1.0,
            filled_qty=1.0,
            net_pnl_usdt=14.5,
            net_pnl_r=2.9,
            closed_at=datetime.now(timezone.utc),
        )
        session.add(closed_trade)

    # /armed
    upd, ctx, msg, _ = _make_update_and_ctx()
    await handlers.cmd_armed(upd, ctx)
    assert "BTC/USDT" in msg.reply_text.call_args.args[0]

    # /positions
    upd, ctx, msg, _ = _make_update_and_ctx()
    await handlers.cmd_positions(upd, ctx)
    assert "ETH/USDT" in msg.reply_text.call_args.args[0]

    # /pnl
    upd, ctx, msg, _ = _make_update_and_ctx()
    await handlers.cmd_pnl(upd, ctx)
    assert "+14.50" in msg.reply_text.call_args.args[0]

    # /stop_all bước 1 -> trả nút bấm callback_data <= 64 bytes
    upd, ctx, msg, _ = _make_update_and_ctx()
    await handlers.cmd_stop_all(upd, ctx)
    kb = msg.reply_text.call_args.kwargs["reply_markup"]
    buttons = [btn for row in kb.inline_keyboard for btn in row]
    cb_datas = [b.callback_data for b in buttons]
    assert "stopall:confirm" in cb_datas
    assert "stopall:cancel" in cb_datas
    assert all(len(c.encode("utf-8")) <= 64 for c in cb_datas)

    # /stop_all bước 2 -> bấm stopall:confirm chuyển ACTIVE -> PAUSED và hủy ARMED
    upd, ctx, msg, cq = _make_update_and_ctx(cb_data="stopall:confirm")
    await handlers.on_stop_all_callback(upd, ctx)
    cq.answer.assert_awaited_once()
    msg.edit_text.assert_awaited_once()

    async with session_scope(factory) as session:
        proj = await get_project(session, "PRJ_STOP")
        assert proj is not None
        assert proj.status == "PAUSED"
        remaining_armed = await armed_mgr.list_armed(session)
        assert remaining_armed == []


@pytest.mark.asyncio
async def test_arm_callback_and_status_info(topic2_env):
    handlers, factory, armed_mgr, _paper_cex, settings, news_guard = topic2_env

    upd, ctx, _, _ = _make_update_and_ctx(["PRJ_ARM", "1000"])
    await handlers.cmd_new_project(upd, ctx)

    async with session_scope(factory) as session:
        sig = SignalRecord(
            project_id=None,
            symbol="ADA/USDT",
            timeframe="4h",
            engine="SD",
            side="long",
            mode="SD",
            tp_mode="SINGLE_TP",
            grade="S",
            score=92,
            entry=0.5,
            sl=0.45,
            tp2=0.65,
            net_rr=3.0,
            blended_rr=3.0,
            status="NEW",
        )
        session.add(sig)
        await session.flush()
        sig_id = sig.id

    cb_arm = f"arm:{sig_id}:s"
    assert len(cb_arm.encode("utf-8")) <= 64

    # Bấm arm:<id>:s và giả lập BadRequest("Message is not modified") vẫn không crash
    upd, ctx, msg, cq = _make_update_and_ctx(cb_data=cb_arm)
    msg.edit_text.side_effect = BadRequest("Message is not modified")
    await handlers.on_arm_callback(upd, ctx)
    cq.answer.assert_awaited_once()

    async with session_scope(factory) as session:
        armed_list = await armed_mgr.list_armed(session, project_id="PRJ_ARM")
        assert len(armed_list) == 1
        assert armed_list[0].id == sig_id

    # Bấm arm:<id>:c -> hủy kèo
    upd, ctx, msg, cq = _make_update_and_ctx(cb_data=f"arm:{sig_id}:c")
    await handlers.on_arm_callback(upd, ctx)
    async with session_scope(factory) as session:
        assert await armed_mgr.list_armed(session, project_id="PRJ_ARM") == []

    # Kiểm tra BotHandlers.status_info() bổ sung watchdog & news_guard
    watchdog = WsWatchdog(
        symbols=["BTC/USDT"],
        ws_watch_fn=AsyncMock(return_value={}),
        rest_fetch_fn=AsyncMock(return_value={}),
        on_ticks=AsyncMock(),
    )
    handlers.watchdog = watchdog
    fake_service = SimpleNamespace(
        feed=SimpleNamespace(
            resolver=SimpleNamespace(loaded_exchanges=lambda: ["binance"]),
            _cache={},
        )
    )
    bot_handlers = BotHandlers(settings, {"watchlist": {}}, fake_service, topic2=handlers)
    info = bot_handlers.status_info()
    assert info["Chế độ"] == "PAPER"
    assert "WS" in info["Watchdog"]
    assert info["NewsGuard"] == "OK"


@pytest.mark.asyncio
async def test_publish_signal_cards_persists_deduplicates_and_arms(topic2_env):
    handlers, factory, armed_mgr, *_ = topic2_env

    upd, ctx, _, _ = _make_update_and_ctx(["PRJ_CARD", "1000"])
    await handlers.cmd_new_project(upd, ctx)

    sig_btc_4h = Signal(
        symbol="BTC/USDT",
        timeframe="4h",
        engine="SD",
        side="long",
        entry=60000.0,
        sl=58000.0,
        tp1=None,
        tp2=66000.0,
        net_rr=3.0,
        blended_rr=3.0,
        grade="A",
        score=88,
        mode="ZONE",
        tp_mode="SINGLE_TP",
        quality_multiplier=1.0,
    )
    sig_eth_1h = Signal(
        symbol="ETH/USDT",
        timeframe="1h",
        engine="SD",
        side="long",
        entry=3000.0,
        sl=2900.0,
        tp1=None,
        tp2=3300.0,
        net_rr=3.0,
        blended_rr=3.0,
        grade="A",
        score=84,
        mode="ZONE",
        tp_mode="SINGLE_TP",
        quality_multiplier=1.0,
    )
    sig_night_ada = Signal(
        symbol="NIGHT/ADA",
        timeframe="4h",
        engine="SD",
        side="short",
        entry=0.25,
        sl=0.26,
        tp1=None,
        tp2=0.22,
        net_rr=3.0,
        blended_rr=3.0,
        grade="S",
        score=92,
        mode="ZONE",
        tp_mode="SINGLE_TP",
        quality_multiplier=1.0,
    )

    fake_bot = SimpleNamespace(send_message=AsyncMock())
    items = [
        ("BTC/USDT", "4h", sig_btc_4h),
        ("ETH/USDT", "1h", sig_eth_1h),
        ("NIGHT/ADA", "4h", sig_night_ada),
    ]

    created_ids = await handlers.publish_signal_cards(
        fake_bot,
        items,
        allowed_timeframes=("4h",),
    )
    assert len(created_ids) == 1
    sig_id = created_ids[0]

    async with session_scope(factory) as session:
        records = list((await session.execute(select(SignalRecord))).scalars().all())
        assert len(records) == 1
        rec = records[0]
        assert rec.id == sig_id
        assert rec.symbol == "BTC/USDT"
        assert rec.timeframe == "4h"
        assert rec.engine == "SD"
        assert rec.status == "NEW"
        assert rec.project_id is None

    fake_bot.send_message.assert_awaited_once()
    call_args = fake_bot.send_message.call_args
    card_text = call_args.args[1]
    assert len(card_text) <= 950
    assert f"#{sig_id}" in card_text
    assert "BTC/USDT" in card_text
    assert "LONG SPOT" in card_text
    assert call_args.kwargs["message_thread_id"] == 20

    kb = call_args.kwargs["reply_markup"]
    buttons = [btn for row in kb.inline_keyboard for btn in row]
    cb_datas = [b.callback_data for b in buttons]
    assert f"arm:{sig_id}:s" in cb_datas
    assert f"arm:{sig_id}:c" in cb_datas
    assert all(len(c.encode("utf-8")) <= 64 for c in cb_datas)

    # Gọi lại lần 2 cùng kèo -> chống trùng, không lưu mới, không gửi thêm tin
    dup_ids = await handlers.publish_signal_cards(
        fake_bot,
        [("BTC/USDT", "4h", sig_btc_4h)],
        allowed_timeframes=("4h",),
    )
    assert dup_ids == []
    assert fake_bot.send_message.await_count == 1

    # Bấm callback arm:<id>:s -> chuyển sang ARMED thành công
    upd, ctx, _msg, cq = _make_update_and_ctx(cb_data=f"arm:{sig_id}:s")
    await handlers.on_arm_callback(upd, ctx)
    cq.answer.assert_awaited_once()

    async with session_scope(factory) as session:
        armed_list = await armed_mgr.list_armed(session, project_id="PRJ_CARD")
        assert len(armed_list) == 1
        assert armed_list[0].id == sig_id
        assert armed_list[0].status == "ARMED"


@pytest.mark.asyncio
async def test_scanner_only_skips_paper_signal_cards(topic2_env):
    handlers, *_ = topic2_env
    sig_btc_4h = Signal(
        symbol="BTC/USDT",
        timeframe="4h",
        engine="SD",
        side="long",
        entry=60000.0,
        sl=58000.0,
        tp1=None,
        tp2=66000.0,
        net_rr=3.0,
        blended_rr=3.0,
        grade="A",
        score=88,
        mode="ZONE",
        tp_mode="SINGLE_TP",
        quality_multiplier=1.0,
    )
    items = [("BTC/USDT", "4h", sig_btc_4h)]
    fake_service = SimpleNamespace(auto_timeframes=("4h",))
    fake_bot = SimpleNamespace(send_message=AsyncMock())

    # Trường hợp 1: run_mode == SCANNER_ONLY (dù có topic2)
    handlers.publish_signal_cards = AsyncMock()
    scanner_handlers = BotHandlers(
        _make_settings("SCANNER_ONLY"),
        {"watchlist": {}},
        fake_service,
        topic2=handlers,
    )
    await scanner_handlers._maybe_publish_paper_cards(fake_bot, items)
    handlers.publish_signal_cards.assert_not_awaited()
    fake_bot.send_message.assert_not_awaited()

    # Trường hợp 2: topic2 is None (dù run_mode == PAPER)
    no_topic2_handlers = BotHandlers(
        _make_settings("PAPER"),
        {"watchlist": {}},
        fake_service,
        topic2=None,
    )
    await no_topic2_handlers._maybe_publish_paper_cards(fake_bot, items)
    fake_bot.send_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_dismiss_new_signal_card_without_error(topic2_env):
    handlers, factory, *_ = topic2_env

    sig_btc_4h = Signal(
        symbol="BTC/USDT",
        timeframe="4h",
        engine="SD",
        side="long",
        entry=60000.0,
        sl=58000.0,
        tp1=None,
        tp2=66000.0,
        net_rr=3.0,
        blended_rr=3.0,
        grade="A",
        score=88,
        mode="ZONE",
        tp_mode="SINGLE_TP",
        quality_multiplier=1.0,
    )
    fake_bot = SimpleNamespace(send_message=AsyncMock())
    created_ids = await handlers.publish_signal_cards(
        fake_bot,
        [("BTC/USDT", "4h", sig_btc_4h)],
        allowed_timeframes=("4h",),
    )
    assert len(created_ids) == 1
    sig_id = created_ids[0]

    # Bấm callback arm:<id>:c trên kèo NEW -> chuyển thẳng sang CANCELLED, không báo lỗi is not ARMED
    upd, ctx, msg, cq = _make_update_and_ctx(cb_data=f"arm:{sig_id}:c")
    await handlers.on_arm_callback(upd, ctx)
    cq.answer.assert_awaited_once()

    edited_text = msg.edit_text.await_args.args[0]
    assert "CANCELLED" in edited_text
    assert "is not ARMED" not in edited_text

    async with session_scope(factory) as session:
        rec = await session.get(SignalRecord, sig_id)
        assert rec is not None
        assert rec.status == "CANCELLED"


def test_format_paper_tick_notifications_open_close_and_blocked():
    tp_trade = Trade(
        project_id="PRJ_TEST",
        symbol="BTC/USDT",
        side="long",
        market_type="SPOT",
        status="CLOSED",
        entry_price=60000.0,
        sl_price=58000.0,
        tp2_price=66000.0,
        target_qty=0.01,
        filled_qty=0.01,
        leverage=1,
        net_pnl_usdt=58.5,
        net_pnl_r=2.92,
        exit_reason="TP2_HIT",
    )
    sl_trade = Trade(
        project_id="PRJ_TEST",
        symbol="ETH/USDT",
        side="short",
        market_type="FUTURES",
        status="CLOSED",
        entry_price=3000.0,
        sl_price=3100.0,
        tp2_price=2700.0,
        target_qty=0.2,
        filled_qty=0.2,
        leverage=3,
        net_pnl_usdt=-21.0,
        net_pnl_r=-1.05,
        exit_reason="SL_HIT",
    )
    opened_trade = Trade(
        project_id="PRJ_TEST",
        symbol="ADA/USDT",
        side="long",
        market_type="SPOT",
        status="OPEN",
        entry_price=0.5,
        sl_price=0.45,
        tp2_price=0.65,
        target_qty=100.0,
        filled_qty=100.0,
        leverage=1,
    )
    decisions = [
        RoutingDecision(
            executed=True,
            signal_id=10,
            symbol="ADA/USDT",
            trade=opened_trade,
            reason="EXECUTED",
        ),
        RoutingDecision(
            executed=False,
            signal_id=11,
            symbol="SOL/USDT",
            trade=None,
            reason="CIRCUIT_BREAKER_ACTIVE",
            warning="Daily loss limit reached",
        ),
    ]

    notes = format_paper_tick_notifications("PRJ_TEST", [tp_trade, sl_trade], decisions)
    assert len(notes) == 4
    assert "CHỐT TP" in notes[0] and "BTC/USDT" in notes[0] and "+58.50 USDT" in notes[0]
    assert "ĐÓNG SL/LỆNH" in notes[1] and "ETH/USDT" in notes[1] and "-21.00 USDT" in notes[1]
    assert "KHỚP LỆNH PAPER" in notes[2] and "ADA/USDT" in notes[2] and "SPOT" in notes[2]
    assert (
        "BỎ QUA KÈO #11" in notes[3]
        and "SOL/USDT" in notes[3]
        and "CIRCUIT_BREAKER_ACTIVE" in notes[3]
        and "Daily loss limit reached" in notes[3]
    )


def test_help_and_radar_text_paper_mode():
    ht = fm.help_text("PAPER")
    assert "/new_project" in ht
    assert "/report" in ht
    assert "/stop_all" in ht
    assert "PAPER" in ht

    rt = fm.radar_text("🎯 /plan — Radar tức thì", [], run_mode="PAPER", min_rr=2.5)
    assert "PAPER" in rt
    assert "2.5" in rt
    assert "SCANNER_ONLY" not in rt


@pytest.mark.asyncio
async def test_arm_callback_prompts_project_picker_when_multiple_active(topic2_env):
    handlers, factory, armed_mgr, *_ = topic2_env

    # Tạo 2 dự án ACTIVE: PRJ_A và PRJ_B
    upd_a, ctx_a, _, _ = _make_update_and_ctx(["PRJ_A", "1000"])
    await handlers.cmd_new_project(upd_a, ctx_a)
    upd_b, ctx_b, _, _ = _make_update_and_ctx(["PRJ_B", "2000"])
    await handlers.cmd_new_project(upd_b, ctx_b)

    async with session_scope(factory) as session:
        sig = SignalRecord(
            project_id=None,
            symbol="SOL/USDT",
            timeframe="4h",
            engine="SD",
            side="long",
            mode="SD",
            tp_mode="SINGLE_TP",
            grade="S",
            score=90,
            entry=150.0,
            sl=140.0,
            tp2=180.0,
            net_rr=3.0,
            blended_rr=3.0,
            status="NEW",
        )
        session.add(sig)
        await session.flush()
        sig_id = sig.id

    # Bấm arm:<id>:s -> giữ nguyên trạng thái NEW và trả keyboard chọn dự án
    upd, ctx, msg, cq = _make_update_and_ctx(cb_data=f"arm:{sig_id}:s")
    msg.text_html = f"<b>🎯 THẺ KÈO #{sig_id} — SOL/USDT (4h)</b>"
    await handlers.on_arm_callback(upd, ctx)
    cq.answer.assert_awaited_once()
    msg.edit_text.assert_awaited_once()

    edit_args = msg.edit_text.call_args
    assert f"THẺ KÈO #{sig_id}" in edit_args.args[0]
    kb = edit_args.kwargs["reply_markup"]
    cb_datas = [btn.callback_data for row in kb.inline_keyboard for btn in row]
    assert f"armp:{sig_id}:PRJ_A" in cb_datas
    assert f"armp:{sig_id}:PRJ_B" in cb_datas
    assert f"arm:{sig_id}:c" in cb_datas
    assert all(len(c.encode("utf-8")) <= 64 for c in cb_datas)

    async with session_scope(factory) as session:
        rec = await session.get(SignalRecord, sig_id)
        assert rec is not None
        assert rec.status == "NEW"
        assert rec.project_id is None

    # Bấm armp:<id>:PRJ_B -> kèo chuyển sang ARMED đúng vào PRJ_B
    upd_pick, ctx_pick, msg_pick, cq_pick = _make_update_and_ctx(
        cb_data=f"armp:{sig_id}:PRJ_B"
    )
    await handlers.on_arm_pick_callback(upd_pick, ctx_pick)
    cq_pick.answer.assert_awaited_once()
    msg_pick.edit_text.assert_awaited_once()
    assert "PRJ_B" in msg_pick.edit_text.call_args.args[0]

    async with session_scope(factory) as session:
        rec = await session.get(SignalRecord, sig_id)
        assert rec is not None
        assert rec.status == "ARMED"
        assert rec.project_id == "PRJ_B"
        armed_b = await armed_mgr.list_armed(session, project_id="PRJ_B")
        assert len(armed_b) == 1 and armed_b[0].id == sig_id
        assert await armed_mgr.list_armed(session, project_id="PRJ_A") == []
