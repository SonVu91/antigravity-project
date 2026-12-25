"""Unit tests cho tầng SQLite Async (WAL, foreign_keys=ON) và 5 bảng ORM v4.4."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from src.database import (
    LedgerEvent,
    Project,
    ProjectLot,
    SignalRecord,
    Trade,
    build_sqlite_url,
    create_async_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)


async def _setup_db(tmp_path: Path, filename: str = "test_bot.db"):
    db_file = tmp_path / filename
    engine = create_async_db_engine(build_sqlite_url(db_file))
    await init_db(engine)
    factory = create_session_factory(engine)
    return engine, factory


@pytest.mark.asyncio
async def test_sqlite_pragmas_enabled(tmp_path: Path) -> None:
    """Kiểm tra WAL, foreign_keys=ON, busy_timeout=5000 và synchronous=NORMAL."""
    engine, factory = await _setup_db(tmp_path, "pragmas.db")
    try:
        async with session_scope(factory) as session:
            journal_mode = (
                await session.execute(text("PRAGMA journal_mode;"))
            ).scalar_one()
            foreign_keys = (
                await session.execute(text("PRAGMA foreign_keys;"))
            ).scalar_one()
            busy_timeout = (
                await session.execute(text("PRAGMA busy_timeout;"))
            ).scalar_one()
            synchronous = (
                await session.execute(text("PRAGMA synchronous;"))
            ).scalar_one()

        assert str(journal_mode).lower() == "wal"
        assert int(foreign_keys) == 1
        assert int(busy_timeout) == 5000
        assert int(synchronous) == 1  # NORMAL = 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_crud_all_five_tables(tmp_path: Path) -> None:
    """Kiểm tra tạo và đọc đủ 5 bảng ORM: Project, Signal, Trade, LedgerEvent, ProjectLot."""
    engine, factory = await _setup_db(tmp_path, "crud.db")
    try:
        async with session_scope(factory) as session:
            project = Project(
                id="PRJ_TEST_500",
                name="Test Vault 500 USDT",
                project_type="USDT_TRADE",
                initial_capital=500.0,
                spot_usdt_available=375.0,
                futures_usdt_available=125.0,
            )
            session.add(project)

            # Signal ở chế độ SCANNER_ONLY (project_id=None)
            scanner_signal = SignalRecord(
                project_id=None,
                symbol="BTC/USDT",
                timeframe="4h",
                engine="SD",
                side="long",
                mode="ZONE",
                tp_mode="SPLIT_TP",
                grade="S",
                score=88,
                entry=90000.0,
                sl=88000.0,
                tp1=93000.0,
                tp2=96000.0,
                net_rr=2.85,
                blended_rr=2.2,
                quality_multiplier=1.0,
            )
            session.add(scanner_signal)
            await session.flush()

            trade = Trade(
                project_id="PRJ_TEST_500",
                signal_id=scanner_signal.id,
                symbol="BTC/USDT",
                side="long",
                market_type="SPOT",
                status="OPEN",
                client_order_id="P01S0001L1",
                exchange_order_id="EX123456",
                order_list_id="OCO999",
                entry_price=90000.0,
                sl_price=88000.0,
                tp1_price=93000.0,
                tp2_price=96000.0,
                target_qty=0.002,
                filled_qty=0.002,
                protected_qty=0.002,
                risk_usdt=5.0,
                opened_at=datetime.now(timezone.utc),
            )
            session.add(trade)
            await session.flush()

            ledger = LedgerEvent(
                project_id="PRJ_TEST_500",
                trade_id=trade.id,
                event_type="TOPUP",
                bucket="SPOT",
                amount_usdt=375.0,
                note="Initial Spot allocation",
            )
            lot = ProjectLot(
                project_id="PRJ_TEST_500",
                asset="BTC",
                qty=0.002,
                avg_cost_usdt=90000.0,
            )
            session.add_all([ledger, lot])

        async with session_scope(factory) as session:
            saved_project = await session.get(Project, "PRJ_TEST_500")
            assert saved_project is not None
            assert saved_project.spot_usdt_available == pytest.approx(375.0)
            assert saved_project.futures_usdt_available == pytest.approx(125.0)
            assert saved_project.status == "ACTIVE"
            assert saved_project.compound_mode == "COMPOUND"

            saved_signal = (
                await session.execute(select(SignalRecord))
            ).scalar_one()
            assert saved_signal.project_id is None
            assert saved_signal.symbol == "BTC/USDT"
            assert saved_signal.status == "NEW"

            saved_trade = (await session.execute(select(Trade))).scalar_one()
            assert saved_trade.protected_qty == pytest.approx(0.002)
            assert saved_trade.client_order_id == "P01S0001L1"
            assert len(saved_trade.client_order_id) <= 20

            saved_ledger = (await session.execute(select(LedgerEvent))).scalar_one()
            assert saved_ledger.bucket == "SPOT"
            assert saved_ledger.amount_usdt == pytest.approx(375.0)

            saved_lot = (await session.execute(select(ProjectLot))).scalar_one()
            assert saved_lot.asset == "BTC"
            assert saved_lot.qty == pytest.approx(0.002)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_project_lot_unique_constraint(tmp_path: Path) -> None:
    """Kiểm tra UniqueConstraint(project_id, asset) trên bảng project_lots."""
    engine, factory = await _setup_db(tmp_path, "unique_lot.db")
    try:
        async with session_scope(factory) as session:
            session.add(
                Project(
                    id="PRJ_LOT",
                    name="Lot Vault",
                    project_type="COIN_ROTATOR",
                    initial_capital=1000.0,
                )
            )
            await session.flush()
            session.add(
                ProjectLot(
                    project_id="PRJ_LOT",
                    asset="ADA",
                    qty=500.0,
                    avg_cost_usdt=0.65,
                )
            )

        with pytest.raises(IntegrityError):
            async with session_scope(factory) as session:
                session.add(
                    ProjectLot(
                        project_id="PRJ_LOT",
                        asset="ADA",
                        qty=250.0,
                        avg_cost_usdt=0.70,
                    )
                )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_foreign_keys_enforced_on_trade(tmp_path: Path) -> None:
    """Kiểm tra PRAGMA foreign_keys=ON chặn chèn Trade với project_id không tồn tại."""
    engine, factory = await _setup_db(tmp_path, "fk.db")
    try:
        with pytest.raises(IntegrityError):
            async with session_scope(factory) as session:
                session.add(
                    Trade(
                        project_id="NON_EXISTENT_PRJ",
                        symbol="ADA/USDT",
                        side="long",
                        market_type="SPOT",
                        status="OPEN",
                        client_order_id="P99S0001L1",
                        entry_price=0.60,
                        sl_price=0.55,
                        tp2_price=0.75,
                        target_qty=100.0,
                    )
                )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_session_scope_rollback_on_exception(tmp_path: Path) -> None:
    """Kiểm tra session_scope tự rollback toàn bộ thay đổi khi có ngoại lệ."""
    engine, factory = await _setup_db(tmp_path, "rollback.db")
    try:
        with pytest.raises(RuntimeError, match="boom"):
            async with session_scope(factory) as session:
                session.add(
                    Project(
                        id="PRJ_ROLLBACK",
                        name="Should Not Persist",
                        project_type="USDT_TRADE",
                        initial_capital=200.0,
                    )
                )
                await session.flush()
                raise RuntimeError("boom")

        async with session_scope(factory) as session:
            persisted = await session.get(Project, "PRJ_ROLLBACK")
            assert persisted is None
    finally:
        await engine.dispose()
