"""Kiểm thử NewsGuard, WsWatchdog và ExecutionRouter (SQLite thật trên tmp_path)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from config.settings import CONFIG_DIR, load_pairs
from src.data.ws_watchdog import WsWatchdog
from src.database.orm_models import Base, SignalRecord
from src.database.project_repo import create_project, get_project
from src.execution.armed_manager import ArmedManager
from src.execution.execution_router import ExecutionRouter
from src.execution.news_guard import NewsGuard, NewsGuardResult
from src.execution.paper_cex import PaperCex


async def _make_session_factory(db_path: Path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, factory


async def _insert_signal(
    session: AsyncSession,
    *,
    symbol: str,
    side: str,
    entry: float,
    sl: float,
    tp2: float,
    tp1: float | None = None,
    tp_mode: str = "SINGLE_TP",
    quality_multiplier: float = 1.0,
) -> SignalRecord:
    sig = SignalRecord(
        project_id=None,
        symbol=symbol,
        timeframe="4h",
        engine="SD",
        side=side,
        mode="RETEST",
        tp_mode=tp_mode,
        grade="A",
        score=85,
        entry=entry,
        sl=sl,
        tp1=tp1,
        tp2=tp2,
        net_rr=3.0,
        blended_rr=3.0,
        quality_multiplier=quality_multiplier,
        status="NEW",
    )
    session.add(sig)
    await session.flush()
    return sig


def test_news_guard_calendar_window_and_missing_file(tmp_path: Path) -> None:
    guard = NewsGuard(calendar_path=CONFIG_DIR / "macro_calendar.yaml")

    # US CPI: 2026-12-10T13:30:00Z -> chặn trong ±60 phút
    inside_before = datetime(2026, 12, 10, 12, 45, tzinfo=timezone.utc)
    res_in = guard.check_calendar(inside_before)
    assert res_in.blocked is True
    assert res_in.source == "calendar"
    assert "US CPI" in res_in.reason

    on_boundary = datetime(2026, 12, 10, 14, 30, tzinfo=timezone.utc)
    assert guard.check_calendar(on_boundary).blocked is True

    outside = datetime(2026, 12, 10, 14, 31, tzinfo=timezone.utc)
    res_out = guard.check_calendar(outside)
    assert res_out.blocked is False
    assert res_out.reason == ""

    # File lịch vắng mặt -> không crash, trả cảnh báo
    missing_guard = NewsGuard(calendar_path=tmp_path / "does_not_exist.yaml")
    res_missing = missing_guard.check_calendar(outside)
    assert res_missing.blocked is False
    assert "not found" in res_missing.warning.lower()


def test_news_guard_ai_fail_open_and_block() -> None:
    async def _run() -> None:
        safe_ts = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)

        async def _failing_ai(_ts: datetime) -> tuple[bool, str]:
            raise RuntimeError("Gemini quota exceeded")

        guard_fail_open = NewsGuard(
            calendar_path=CONFIG_DIR / "macro_calendar.yaml",
            ai_checker=_failing_ai,
        )
        res = await guard_fail_open.check(safe_ts)
        assert res.blocked is False
        assert res.source == "ai_fail_open"
        assert "Gemini quota exceeded" in res.warning

        async def _blocking_ai(_ts: datetime) -> tuple[bool, str]:
            return True, "Breaking macro shock"

        guard_block = NewsGuard(
            calendar_path=CONFIG_DIR / "macro_calendar.yaml",
            ai_checker=_blocking_ai,
        )
        res_block = await guard_block.check(safe_ts)
        assert res_block.blocked is True
        assert res_block.source == "ai"
        assert res_block.reason == "Breaking macro shock"

    asyncio.run(_run())


def test_ws_watchdog_ws_and_rest_fallback() -> None:
    async def _run() -> None:
        received: list[dict[str, float]] = []

        async def _on_ticks(ticks: dict[str, float]) -> None:
            received.append(dict(ticks))

        async def _ws_ok(_symbols) -> dict[str, float]:
            return {"BTC/USDT": 95000.0}

        async def _rest_unused(_symbols) -> dict[str, float]:
            return {"BTC/USDT": 94900.0}

        t0 = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
        wd_ok = WsWatchdog(
            symbols=["BTC/USDT"],
            ws_watch_fn=_ws_ok,
            rest_fetch_fn=_rest_unused,
            on_ticks=_on_ticks,
            stale_timeout_s=1.0,
            rest_poll_interval_s=0.01,
        )
        ticks = await wd_ok.step_once(now=t0)
        assert ticks == {"BTC/USDT": 95000.0}
        assert received == [{"BTC/USDT": 95000.0}]
        st = wd_ok.status(now=t0 + timedelta(seconds=5))
        assert st.mode == "WS"
        assert st.reconnect_count == 0
        assert st.stale_seconds == 5.0

        # Khi WS timeout -> chuyển REST_FALLBACK, tăng reconnect_count và vẫn giao ticks
        received.clear()

        async def _ws_slow(_symbols) -> dict[str, float]:
            await asyncio.sleep(0.25)
            return {"BTC/USDT": 95000.0}

        async def _rest_ok(_symbols) -> dict[str, float]:
            return {"BTC/USDT": 94850.0}

        wd_fb = WsWatchdog(
            symbols=["BTC/USDT"],
            ws_watch_fn=_ws_slow,
            rest_fetch_fn=_rest_ok,
            on_ticks=_on_ticks,
            stale_timeout_s=0.03,
            rest_poll_interval_s=0.01,
        )
        fb_ticks = await wd_fb.step_once(now=t0)
        assert fb_ticks == {"BTC/USDT": 94850.0}
        assert received == [{"BTC/USDT": 94850.0}]
        st_fb = wd_fb.status(now=t0)
        assert st_fb.mode == "REST_FALLBACK"
        assert st_fb.reconnect_count == 1
        assert st_fb.last_error != ""

        await wd_fb.run(max_iterations=1)
        assert wd_fb.reconnect_count == 2
        wd_fb.stop()
        assert wd_fb.status(now=t0).mode == "STOPPED"

    asyncio.run(_run())


def test_router_blocks_news_and_unfavorable_funding(tmp_path: Path) -> None:
    async def _run() -> None:
        engine, session_factory = await _make_session_factory(tmp_path / "router_block.db")
        try:
            paper_cex = PaperCex()
            armed_mgr = ArmedManager()
            news_guard = NewsGuard(calendar_path=CONFIG_DIR / "macro_calendar.yaml")
            router = ExecutionRouter(
                paper_cex=paper_cex,
                armed_manager=armed_mgr,
                news_guard=news_guard,
                pairs_cfg=load_pairs(),
            )

            cpi_time = datetime(2026, 12, 10, 13, 15, tzinfo=timezone.utc)
            news_res = await router.check_news_before_db(now=cpi_time)
            assert news_res.blocked is True

            async with session_factory() as session:
                await create_project(session, "PRJ_BLK", "Block Test", 10000.0)
                sig_long = await _insert_signal(
                    session,
                    symbol="BTC/USDT",
                    side="long",
                    entry=100.0,
                    sl=95.0,
                    tp2=115.0,
                )
                await armed_mgr.arm_signal(session, "PRJ_BLK", sig_long.id)

                _closed, decisions = await router.process_tick(
                    session,
                    "PRJ_BLK",
                    "BTC/USDT",
                    price=99.5,
                    news_result=news_res,
                    now=cpi_time,
                )
                assert len(decisions) == 1
                assert decisions[0].executed is False
                assert "US CPI" in decisions[0].reason

                # Short Futures bị chặn khi funding 24h = -0.15% < -0.09%
                sig_short = await _insert_signal(
                    session,
                    symbol="ADA/USDT",
                    side="short",
                    entry=1.0,
                    sl=1.05,
                    tp2=0.85,
                )
                await armed_mgr.arm_signal(session, "PRJ_BLK", sig_short.id)

                safe_time = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
                _closed2, decisions2 = await router.process_tick(
                    session,
                    "PRJ_BLK",
                    "ADA/USDT",
                    price=1.01,
                    funding_rate_24h_pct=-0.15,
                    news_result=NewsGuardResult(blocked=False),
                    now=safe_time,
                )
                assert len(decisions2) == 1
                assert decisions2[0].executed is False
                assert "funding_rate_below_min" in decisions2[0].reason
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(_run())


def test_router_executes_spot_long_and_futures_short(tmp_path: Path) -> None:
    async def _run() -> None:
        engine, session_factory = await _make_session_factory(tmp_path / "router_exec.db")
        try:
            paper_cex = PaperCex()
            armed_mgr = ArmedManager()
            router = ExecutionRouter(
                paper_cex=paper_cex,
                armed_manager=armed_mgr,
                pairs_cfg=load_pairs(),
            )
            now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)

            async with session_factory() as session:
                project = await create_project(session, "PRJ_EX", "Exec Test", 10000.0)
                initial_spot = project.spot_usdt_available
                initial_fut = project.futures_usdt_available

                sig_long = await _insert_signal(
                    session,
                    symbol="BTC/USDT",
                    side="long",
                    entry=100.0,
                    sl=95.0,
                    tp2=115.0,
                )
                await armed_mgr.arm_signal(session, "PRJ_EX", sig_long.id)

                _closed, dec_long = await router.process_tick(
                    session,
                    "PRJ_EX",
                    "BTC/USDT",
                    price=99.8,
                    now=now,
                )
                assert len(dec_long) == 1
                assert dec_long[0].executed is True
                t_long = dec_long[0].trade
                assert t_long is not None
                assert t_long.market_type == "SPOT"
                assert t_long.leverage == 1
                assert t_long.status == "OPEN"
                assert project.spot_usdt_available < initial_spot
                assert project.futures_usdt_available == initial_fut

                sig_short = await _insert_signal(
                    session,
                    symbol="ADA/USDT",
                    side="short",
                    entry=1.0,
                    sl=1.05,
                    tp2=0.85,
                )
                await armed_mgr.arm_signal(session, "PRJ_EX", sig_short.id)

                _closed2, dec_short = await router.process_tick(
                    session,
                    "PRJ_EX",
                    "ADA/USDT",
                    price=1.01,
                    funding_rate_24h_pct=-0.02,
                    now=now + timedelta(minutes=5),
                )
                assert len(dec_short) == 1
                assert dec_short[0].executed is True
                t_short = dec_short[0].trade
                assert t_short is not None
                assert t_short.market_type == "FUTURES"
                assert t_short.leverage == 3
                assert t_short.status == "OPEN"
                assert project.futures_usdt_available < initial_fut
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(_run())


def test_router_circuit_breaker_after_three_consecutive_losses(tmp_path: Path) -> None:
    async def _run() -> None:
        engine, session_factory = await _make_session_factory(tmp_path / "router_cb.db")
        try:
            paper_cex = PaperCex()
            armed_mgr = ArmedManager()
            router = ExecutionRouter(
                paper_cex=paper_cex,
                armed_manager=armed_mgr,
                pairs_cfg=load_pairs(),
            )
            t0 = datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)

            async with session_factory() as session:
                await create_project(session, "PRJ_CB", "CB Test", 10000.0)

                # 3 lệnh liên tiếp chạm SL (net_pnl_r <= -0.3)
                for idx in range(3):
                    sig = await _insert_signal(
                        session,
                        symbol="BTC/USDT",
                        side="long",
                        entry=100.0,
                        sl=95.0,
                        tp2=115.0,
                    )
                    await armed_mgr.arm_signal(session, "PRJ_CB", sig.id)

                    open_ts = t0 + timedelta(hours=idx * 2)
                    _, decs = await router.process_tick(
                        session,
                        "PRJ_CB",
                        "BTC/USDT",
                        price=99.5,
                        now=open_ts,
                    )
                    assert len(decs) == 1 and decs[0].executed is True

                    close_ts = open_ts + timedelta(hours=1)
                    closed, _ = await router.process_tick(
                        session,
                        "PRJ_CB",
                        "BTC/USDT",
                        price=94.5,
                        now=close_ts,
                    )
                    assert len(closed) == 1
                    assert closed[0].net_pnl_r is not None
                    assert closed[0].net_pnl_r <= -0.3

                project = await get_project(session, "PRJ_CB")
                assert project is not None
                assert project.circuit_breaker_until is not None

                # Kèo thứ 4 chạm entry trong thời gian khóa 24h -> phải bị chặn
                sig4 = await _insert_signal(
                    session,
                    symbol="ADA/USDT",
                    side="long",
                    entry=1.0,
                    sl=0.95,
                    tp2=1.15,
                )
                await armed_mgr.arm_signal(session, "PRJ_CB", sig4.id)

                _, dec4 = await router.process_tick(
                    session,
                    "PRJ_CB",
                    "ADA/USDT",
                    price=0.99,
                    now=t0 + timedelta(hours=7),
                )
                assert len(dec4) == 1
                assert dec4[0].executed is False
                assert dec4[0].reason == "CIRCUIT_BREAKER_ACTIVE"
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(_run())


def test_cex_feed_fetch_ticker_price_and_funding_rate() -> None:
    import pytest
    from src.data.cex_feed import CexFeed, FeedError
    from src.data.symbol_resolver import SymbolResolver

    class FakeTickerEx:
        def __init__(self, ticker=None, funding=None, fail_ticker=False, fail_funding=False):
            self.markets = {
                "BTC/USDT": {"base": "BTC", "quote": "USDT", "spot": True, "active": True},
            }
            self._ticker = ticker
            self._funding = funding
            self._fail_ticker = fail_ticker
            self._fail_funding = fail_funding

        async def load_markets(self, reload=False):
            return self.markets

        async def fetch_ticker(self, symbol):
            if self._fail_ticker:
                raise RuntimeError("network error")
            return self._ticker

        async def fetch_funding_rate(self, symbol):
            if self._fail_funding:
                raise RuntimeError("no swap market")
            return self._funding

        async def close(self):
            pass

    async def _run() -> None:
        # 1. Ưu tiên `last` (bỏ qua high/low 24h) và quy đổi funding 8h -> %/24h
        ex_last = FakeTickerEx(
            ticker={"last": 65123.5, "close": 65000.0, "high": 70000.0, "low": 60000.0},
            funding={"fundingRate": -0.0004},
        )
        resolver1 = SymbolResolver(exchange_factory=lambda _n: ex_last, order=("binance",))
        feed1 = CexFeed(resolver1)
        assert await feed1.fetch_ticker_price("BTC", "USDT") == pytest.approx(65123.5)
        assert await feed1.fetch_funding_rate_24h_pct("BTC", "USDT") == pytest.approx(-0.12)

        # 2. Fallback (bid + ask)/2 khi last & close rỗng/0; fail-open funding về 0.0 khi lỗi
        ex_bidask = FakeTickerEx(
            ticker={"last": None, "close": 0, "bid": 100.0, "ask": 102.0, "high": 150.0, "low": 50.0},
            fail_funding=True,
        )
        resolver2 = SymbolResolver(exchange_factory=lambda _n: ex_bidask, order=("binance",))
        feed2 = CexFeed(resolver2)
        assert await feed2.fetch_ticker_price("BTC", "USDT") == pytest.approx(101.0)
        assert await feed2.fetch_funding_rate_24h_pct("BTC", "USDT") == pytest.approx(0.0)

        # 3. Tất cả sàn lỗi -> raise FeedError
        ex_fail = FakeTickerEx(fail_ticker=True)
        resolver3 = SymbolResolver(exchange_factory=lambda _n: ex_fail, order=("binance",))
        feed3 = CexFeed(resolver3)
        with pytest.raises(FeedError):
            await feed3.fetch_ticker_price("BTC", "USDT")

    asyncio.run(_run())
