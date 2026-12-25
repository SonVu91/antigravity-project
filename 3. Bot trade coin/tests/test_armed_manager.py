"""Kiểm thử ArmedManager (tối đa 1 Long + 1 Short/cặp, asyncio.Lock, Auto-Recall)."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from src.database.db_session import (
    create_async_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from src.database.orm_models import SignalRecord
from src.database.project_repo import create_project
from src.execution import ArmedManager


def _new_signal(
    symbol: str,
    side: str,
    entry: float,
    sl: float,
    tp2: float,
) -> SignalRecord:
    return SignalRecord(
        project_id=None,
        symbol=symbol,
        timeframe="4h",
        engine="SD",
        side=side,
        mode="LIMIT",
        tp_mode="SINGLE_TP",
        grade="A",
        score=75,
        entry=entry,
        sl=sl,
        tp1=None,
        tp2=tp2,
        net_rr=2.5,
        blended_rr=2.5,
        quality_multiplier=0.75,
        status="NEW",
    )


def test_arm_one_long_one_short_and_replace_policy(tmp_path: Path) -> None:
    """Cho phép tối đa 1 Long + 1 Short ARMED mỗi cặp; chặn trùng chiều hoặc thay thế sạch."""

    async def _run() -> None:
        engine = create_async_db_engine(db_path=tmp_path / "armed_policy.db")
        try:
            await init_db(engine)
            factory = create_session_factory(engine)
            mgr = ArmedManager()

            async with session_scope(factory) as session:
                await create_project(
                    session,
                    project_id="PRJ_ARM",
                    name="Armed Test",
                    initial_capital=1000.0,
                )
                long1 = _new_signal("BTC/USDT", "long", entry=100.0, sl=95.0, tp2=115.0)
                short1 = _new_signal("BTC/USDT", "short", entry=110.0, sl=115.0, tp2=95.0)
                long2 = _new_signal("BTC/USDT", "long", entry=98.0, sl=93.0, tp2=112.0)
                session.add_all([long1, short1, long2])
                await session.flush()

                armed_l1 = await mgr.arm_signal(session, "PRJ_ARM", long1.id)
                armed_s1 = await mgr.arm_signal(session, "PRJ_ARM", short1.id)
                assert armed_l1.status == "ARMED"
                assert armed_l1.project_id == "PRJ_ARM"
                assert armed_s1.status == "ARMED"

                listed = await mgr.list_armed(session, project_id="PRJ_ARM", symbol="BTC/USDT")
                assert {s.id for s in listed} == {long1.id, short1.id}

                # Chặn kèo Long thứ 2 khi replace_existing=False
                with pytest.raises(ValueError, match="already has an ARMED"):
                    await mgr.arm_signal(session, "PRJ_ARM", long2.id, replace_existing=False)

                # Thay thế sạch khi replace_existing=True
                armed_l2 = await mgr.arm_signal(
                    session, "PRJ_ARM", long2.id, replace_existing=True
                )
                assert armed_l2.status == "ARMED"
                assert long1.status == "CANCELLED"

                # Hủy kèo Short
                cancelled_s1 = await mgr.cancel_armed(session, short1.id)
                assert cancelled_s1.status == "CANCELLED"

                listed_after = await mgr.list_armed(session, project_id="PRJ_ARM")
                assert [s.id for s in listed_after] == [long2.id]
        finally:
            await engine.dispose()

    asyncio.run(_run())


def test_auto_recall_on_sl_and_tp2_breach(tmp_path: Path) -> None:
    """Auto-Recall chuyển kèo ARMED sang EXPIRED khi giá vỡ SL hoặc chạy chạm TP2 trước khi khớp."""

    async def _run() -> None:
        engine = create_async_db_engine(db_path=tmp_path / "armed_recall.db")
        try:
            await init_db(engine)
            factory = create_session_factory(engine)
            mgr = ArmedManager()

            async with session_scope(factory) as session:
                await create_project(
                    session,
                    project_id="PRJ_REC",
                    name="Recall Test",
                    initial_capital=1000.0,
                )
                long_sig = _new_signal("ADA/USDT", "long", entry=1.0, sl=0.90, tp2=1.20)
                short_sig = _new_signal("ADA/USDT", "short", entry=1.15, sl=1.25, tp2=0.95)
                session.add_all([long_sig, short_sig])
                await session.flush()

                await mgr.arm_signal(session, "PRJ_REC", long_sig.id)
                await mgr.arm_signal(session, "PRJ_REC", short_sig.id)

                # Giá tăng chạm 1.21 -> Long đã chạy quá TP2 (1.20) -> EXPIRED; Short vẫn sống (sl=1.25, tp2=0.95)
                recalled_1 = await mgr.check_auto_recall(
                    session,
                    project_id="PRJ_REC",
                    symbol="ADA/USDT",
                    current_price=1.21,
                )
                assert [s.id for s in recalled_1] == [long_sig.id]
                assert long_sig.status == "EXPIRED"
                assert short_sig.status == "ARMED"

                # Giá tăng tiếp chạm 1.26 -> Short vỡ SL (1.25) -> EXPIRED
                recalled_2 = await mgr.check_auto_recall(
                    session,
                    project_id="PRJ_REC",
                    symbol="ADA/USDT",
                    current_price=1.26,
                )
                assert [s.id for s in recalled_2] == [short_sig.id]
                assert short_sig.status == "EXPIRED"
        finally:
            await engine.dispose()

    asyncio.run(_run())


def test_find_triggered_armed_filters_recalled_and_returns_entries(tmp_path: Path) -> None:
    """find_triggered_armed chạy Auto-Recall trước và chỉ trả kèo còn sống chạm vùng entry."""

    async def _run() -> None:
        engine = create_async_db_engine(db_path=tmp_path / "armed_trigger.db")
        try:
            await init_db(engine)
            factory = create_session_factory(engine)
            mgr = ArmedManager()

            async with session_scope(factory) as session:
                await create_project(
                    session,
                    project_id="PRJ_TRG",
                    name="Trigger Test",
                    initial_capital=1000.0,
                )
                # Long chạm cả entry=100 lẫn sl=95 trong cùng nến (low=94) -> phải bị Auto-Recall, KHÔNG trigger
                long_dead = _new_signal("BTC/USDT", "long", entry=100.0, sl=95.0, tp2=115.0)
                # Short entry=108, sl=115, tp2=90; nến high=109, low=94 -> chạm entry, chưa chạm sl/tp2 -> TRIGGER
                short_live = _new_signal("BTC/USDT", "short", entry=108.0, sl=115.0, tp2=90.0)
                session.add_all([long_dead, short_live])
                await session.flush()

                await mgr.arm_signal(session, "PRJ_TRG", long_dead.id)
                await mgr.arm_signal(session, "PRJ_TRG", short_live.id)

                triggered = await mgr.find_triggered_armed(
                    session,
                    project_id="PRJ_TRG",
                    symbol="BTC/USDT",
                    current_price=102.0,
                    high=109.0,
                    low=94.0,
                )
                assert long_dead.status == "EXPIRED"
                assert [s.id for s in triggered] == [short_live.id]
        finally:
            await engine.dispose()

    asyncio.run(_run())
