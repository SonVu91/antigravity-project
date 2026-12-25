"""Kiểm thử PaperCex (Spot-First, tách 2 ngăn vốn, SINGLE_TP, phí/trượt giá/Funding)."""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest
from sqlalchemy import select

from src.database.db_session import (
    create_async_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from src.database.orm_models import LedgerEvent, ProjectLot, SignalRecord
from src.database.project_repo import create_project, get_project
from src.execution import PaperCex, make_client_order_id


def _make_signal(
    symbol: str = "BTC/USDT",
    side: str = "long",
    entry: float = 100.0,
    sl: float = 95.0,
    tp2: float = 115.0,
) -> SignalRecord:
    return SignalRecord(
        project_id=None,
        symbol=symbol,
        timeframe="4h",
        engine="SD",
        side=side,
        mode="LIMIT",
        tp_mode="SINGLE_TP",
        grade="S",
        score=88,
        entry=entry,
        sl=sl,
        tp1=None,
        tp2=tp2,
        net_rr=3.0,
        blended_rr=3.0,
        quality_multiplier=1.0,
        status="NEW",
    )


def test_make_client_order_id_constraints() -> None:
    """clientOrderId luôn <= 20 ký tự và chỉ chứa ký tự chữ+số ASCII."""
    cases = [
        ("PRJ_01", 42, "long", 1),
        ("PRJ-LONG-NAME-2026-ALPHA_BETA", 999999, "short", 12),
        ("!!!___---", None, "long", 1),
        ("P1", 12345678901234567890, "short", 99),
    ]
    for project_id, signal_id, side, seq in cases:
        cid = make_client_order_id(project_id, signal_id, side, seq=seq)
        assert 1 <= len(cid) <= 20
        assert re.fullmatch(r"[A-Za-z0-9]+", cid) is not None


def test_long_spot_open_and_tp_close(tmp_path: Path) -> None:
    """Long mở ở ngăn SPOT, cập nhật project_lots, đóng TP hoàn gốc + lãi ròng và ghi LedgerEvent."""

    async def _run() -> None:
        engine = create_async_db_engine(db_path=tmp_path / "paper_spot.db")
        try:
            await init_db(engine)
            factory = create_session_factory(engine)
            cex = PaperCex()

            async with session_scope(factory) as session:
                await create_project(
                    session,
                    project_id="PRJ_SPOT",
                    name="Spot Test",
                    initial_capital=1000.0,
                    spot_ratio=0.75,
                    futures_ratio=0.25,
                )
                sig = _make_signal(symbol="ADA/USDT", side="long", entry=1.0, sl=0.9, tp2=1.2)
                session.add(sig)
                await session.flush()

                trade = await cex.open_order(
                    session,
                    project_id="PRJ_SPOT",
                    symbol="ADA/USDT",
                    side="long",
                    entry_price=1.0,
                    sl_price=0.9,
                    tp2_price=1.2,
                    qty=200.0,
                    signal_id=sig.id,
                    leverage=3,  # SPOT phải ép về 1
                    risk_usdt=20.0,
                    fee_rate_in=0.001,
                )
                assert trade.market_type == "SPOT"
                assert trade.leverage == 1
                assert trade.status == "OPEN"
                assert trade.filled_qty == pytest.approx(200.0)
                assert trade.protected_qty == pytest.approx(200.0)
                assert trade.client_order_id is not None
                assert len(trade.client_order_id) <= 20
                assert sig.status == "EXECUTED"

                proj = await get_project(session, "PRJ_SPOT")
                assert proj is not None
                assert proj.spot_usdt_available == pytest.approx(550.0)
                assert proj.futures_usdt_available == pytest.approx(250.0)

                lot_stmt = select(ProjectLot).where(
                    ProjectLot.project_id == "PRJ_SPOT",
                    ProjectLot.asset == "ADA",
                )
                lot = (await session.execute(lot_stmt)).scalar_one()
                assert lot.qty == pytest.approx(200.0)
                assert lot.avg_cost_usdt == pytest.approx(1.0)

                closed_list = await cex.process_price_tick(
                    session,
                    project_id="PRJ_SPOT",
                    symbol="ADA/USDT",
                    price=1.2,
                    fee_rate_out=0.001,
                )
                assert len(closed_list) == 1
                closed = closed_list[0]
                assert closed.status == "CLOSED"
                assert closed.exit_reason == "TP"

                # gross = (1.2 - 1.0) * 200 = 40.0
                # fee_in = 200 * 0.001 = 0.2, fee_out = 240 * 0.001 = 0.24 -> total_fees = 0.44
                # net_pnl = 40.0 - 0.44 = 39.56
                assert closed.fees_usdt == pytest.approx(0.44)
                assert closed.net_pnl_usdt == pytest.approx(39.56)
                assert closed.net_pnl_r == pytest.approx(39.56 / 20.0)

                proj_after = await get_project(session, "PRJ_SPOT")
                assert proj_after is not None
                assert proj_after.spot_usdt_available == pytest.approx(750.0 + 39.56)
                assert proj_after.futures_usdt_available == pytest.approx(250.0)

                lot_after = (await session.execute(lot_stmt)).scalar_one()
                assert lot_after.qty == pytest.approx(0.0)

                ev_stmt = select(LedgerEvent).where(
                    LedgerEvent.project_id == "PRJ_SPOT",
                    LedgerEvent.event_type == "TRADE_PNL",
                )
                events = list((await session.execute(ev_stmt)).scalars().all())
                assert len(events) == 1
                assert events[0].bucket == "SPOT"
                assert events[0].amount_usdt == pytest.approx(39.56)
        finally:
            await engine.dispose()

    asyncio.run(_run())


def test_short_futures_sl_with_slippage_and_funding(tmp_path: Path) -> None:
    """Short mở ở ngăn FUTURES, đóng SL có trượt giá + funding và ghi đủ 2 LedgerEvent."""

    async def _run() -> None:
        engine = create_async_db_engine(db_path=tmp_path / "paper_futures.db")
        try:
            await init_db(engine)
            factory = create_session_factory(engine)
            cex = PaperCex()

            async with session_scope(factory) as session:
                await create_project(
                    session,
                    project_id="PRJ_FUT",
                    name="Futures Test",
                    initial_capital=1000.0,
                    spot_ratio=0.75,
                    futures_ratio=0.25,
                )

                trade = await cex.open_order(
                    session,
                    project_id="PRJ_FUT",
                    symbol="BTC/USDT",
                    side="short",
                    entry_price=100.0,
                    sl_price=105.0,
                    tp2_price=85.0,
                    qty=3.0,
                    leverage=3,
                    risk_usdt=15.0,
                    fee_rate_in=0.001,
                )
                assert trade.market_type == "FUTURES"
                assert trade.leverage == 3

                # notional = 300, margin = 300 / 3 = 100
                proj = await get_project(session, "PRJ_FUT")
                assert proj is not None
                assert proj.spot_usdt_available == pytest.approx(750.0)
                assert proj.futures_usdt_available == pytest.approx(150.0)

                closed_list = await cex.process_price_tick(
                    session,
                    project_id="PRJ_FUT",
                    symbol="BTC/USDT",
                    price=106.0,
                    high=106.0,
                    low=99.0,
                    fee_rate_out=0.001,
                    slippage_sl=0.002,
                    funding_usdt=1.5,
                )
                assert len(closed_list) == 1
                closed = closed_list[0]
                assert closed.status == "CLOSED"
                assert closed.exit_reason == "SL"

                # exit_px = 105.0 * (1 + 0.002) = 105.21
                # gross = (100.0 - 105.21) * 3 = -15.63
                # fee_in = 300 * 0.001 = 0.3, fee_out = 315.63 * 0.001 = 0.31563
                # net_pnl = -15.63 - 0.61563 - 1.5 = -17.74563
                expected_exit = 105.0 * 1.002
                expected_gross = (100.0 - expected_exit) * 3.0
                expected_fees = 300.0 * 0.001 + (expected_exit * 3.0) * 0.001
                expected_net = expected_gross - expected_fees - 1.5

                assert closed.funding_usdt == pytest.approx(1.5)
                assert closed.net_pnl_usdt == pytest.approx(expected_net)

                proj_after = await get_project(session, "PRJ_FUT")
                assert proj_after is not None
                assert proj_after.spot_usdt_available == pytest.approx(750.0)
                assert proj_after.futures_usdt_available == pytest.approx(250.0 + expected_net)

                ev_stmt = select(LedgerEvent).where(
                    LedgerEvent.project_id == "PRJ_FUT",
                    LedgerEvent.trade_id == trade.id,
                )
                events = list((await session.execute(ev_stmt)).scalars().all())
                by_type = {ev.event_type: ev for ev in events}
                assert set(by_type.keys()) == {"TRADE_PNL", "FUNDING"}
                assert by_type["TRADE_PNL"].bucket == "FUTURES"
                assert by_type["TRADE_PNL"].amount_usdt == pytest.approx(expected_net)
                assert by_type["FUNDING"].bucket == "FUTURES"
                assert by_type["FUNDING"].amount_usdt == pytest.approx(-1.5)
        finally:
            await engine.dispose()

    asyncio.run(_run())


def test_bucket_isolation_single_position_lock_and_sl_priority(tmp_path: Path) -> None:
    """Kiểm tra cách ly 2 ngăn, khóa 1 vị thế mở/cặp và ưu tiên SL trước TP trong 1 nến."""

    async def _run() -> None:
        engine = create_async_db_engine(db_path=tmp_path / "paper_rules.db")
        try:
            await init_db(engine)
            factory = create_session_factory(engine)
            cex = PaperCex()

            async with session_scope(factory) as session:
                await create_project(
                    session,
                    project_id="PRJ_RULE",
                    name="Rules Test",
                    initial_capital=1000.0,
                    spot_ratio=0.75,
                    futures_ratio=0.25,
                )

                # Hết ngăn FUTURES (250) không được móc sang ngăn SPOT (750)
                with pytest.raises(ValueError, match="Insufficient FUTURES"):
                    await cex.open_order(
                        session,
                        project_id="PRJ_RULE",
                        symbol="BTC/USDT",
                        side="short",
                        entry_price=100.0,
                        sl_price=110.0,
                        tp2_price=80.0,
                        qty=9.0,  # notional=900, margin=300 > 250
                        leverage=3,
                    )

                # Mở 1 vị thế Long trên BTC/USDT
                t1 = await cex.open_order(
                    session,
                    project_id="PRJ_RULE",
                    symbol="BTC/USDT",
                    side="long",
                    entry_price=100.0,
                    sl_price=95.0,
                    tp2_price=110.0,
                    qty=2.0,
                )

                # Mở lệnh thứ 2 cùng cặp BTC/USDT phải bị chặn
                with pytest.raises(ValueError, match="Active position already exists"):
                    await cex.open_order(
                        session,
                        project_id="PRJ_RULE",
                        symbol="BTC/USDT",
                        side="short",
                        entry_price=100.0,
                        sl_price=105.0,
                        tp2_price=90.0,
                        qty=1.0,
                        leverage=2,
                    )

                # Nến vừa chạm SL (low=94 <= 95) vừa chạm TP (high=115 >= 110) -> ưu tiên SL
                closed = await cex.process_price_tick(
                    session,
                    project_id="PRJ_RULE",
                    symbol="BTC/USDT",
                    price=105.0,
                    high=115.0,
                    low=94.0,
                )
                assert len(closed) == 1
                assert closed[0].id == t1.id
                assert closed[0].exit_reason == "SL"
        finally:
            await engine.dispose()

    asyncio.run(_run())
