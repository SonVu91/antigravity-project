"""Unit & async integration tests cho project_manager.py và project_repo.py."""
from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from src.core.project_manager import (
    INITIAL_CAPITAL_NOTE,
    apply_cash_adjustment,
    check_ledger_drift,
    compute_updated_lot,
    create_project_state,
    reserve_bucket_funds,
    settle_bucket_funds,
    transition_status,
)
from src.database.db_session import (
    create_async_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from src.database.orm_models import LedgerEvent, Trade
from src.database.project_repo import (
    adjust_project_capital,
    create_project,
    get_project,
    get_project_analytics,
    list_projects,
    set_project_status,
    upsert_project_lot,
)


def test_core_modules_do_not_import_sqlalchemy_or_database() -> None:
    """Đảm bảo kiến trúc 1 chiều: src/core không import sqlalchemy hay src.database."""
    root = Path(__file__).resolve().parents[1]
    for rel_path in ("src/core/project_manager.py", "src/core/analytics.py"):
        tree = ast.parse((root / rel_path).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("sqlalchemy")
                    assert not alias.name.startswith("src.database")
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("sqlalchemy")
                assert not node.module.startswith("src.database")


def test_create_project_state_usdt_trade_and_coin_rotator() -> None:
    usdt = create_project_state("PRJ_01", "Main USDT", 1000.0)
    assert usdt.project_type == "USDT_TRADE"
    assert usdt.status == "ACTIVE"
    assert usdt.spot_ratio == pytest.approx(0.75)
    assert usdt.futures_ratio == pytest.approx(0.25)
    assert usdt.spot_usdt_available == pytest.approx(750.0)
    assert usdt.futures_usdt_available == pytest.approx(250.0)
    assert usdt.total_available_usdt == pytest.approx(1000.0)

    rotator = create_project_state(
        "PRJ_ROT",
        "ADA-NIGHT Rotator",
        500.0,
        project_type="COIN_ROTATOR",
        spot_ratio=0.5,
        futures_ratio=0.5,
    )
    assert rotator.spot_ratio == pytest.approx(1.0)
    assert rotator.futures_ratio == pytest.approx(0.0)
    assert rotator.spot_usdt_available == pytest.approx(500.0)
    assert rotator.futures_usdt_available == pytest.approx(0.0)

    with pytest.raises(ValueError):
        create_project_state("PRJ_BAD", "Bad Capital", 0.0)
    with pytest.raises(ValueError):
        create_project_state("PRJ_BAD2", "Bad Ratio", 1000.0, spot_ratio=0.6, futures_ratio=0.6)


def test_bucket_isolation_cash_adjustment_reserve_and_settle() -> None:
    state = create_project_state("PRJ_ISO", "Isolated", 1000.0)

    # TOPUP SPOT không ảnh hưởng FUTURES
    state, delta = apply_cash_adjustment(state, "topup", "spot", 200.0, note="add spot")
    assert state.spot_usdt_available == pytest.approx(950.0)
    assert state.futures_usdt_available == pytest.approx(250.0)
    assert delta.event_type == "TOPUP"
    assert delta.bucket == "SPOT"
    assert delta.amount_usdt == pytest.approx(200.0)

    # Chặn rút vượt ngăn FUTURES dù ngăn SPOT vẫn còn 950 USDT (cách ly tuyệt đối)
    with pytest.raises(ValueError, match="Insufficient FUTURES"):
        apply_cash_adjustment(state, "WITHDRAW", "FUTURES", 300.0)

    # Rút hợp lệ ngăn FUTURES -> LedgerDelta mang dấu âm
    state, w_delta = apply_cash_adjustment(state, "withdraw", "futures", 100.0, note="take profit")
    assert state.futures_usdt_available == pytest.approx(150.0)
    assert w_delta.amount_usdt == pytest.approx(-100.0)

    # Chặn đặt lệnh vượt ngăn FUTURES
    with pytest.raises(ValueError, match="Insufficient FUTURES"):
        reserve_bucket_funds(state, "FUTURES", 200.0)

    # Tạm giữ và tất toán ngăn SPOT
    state = reserve_bucket_funds(state, "SPOT", 300.0)
    assert state.spot_usdt_available == pytest.approx(650.0)

    state = settle_bucket_funds(
        state,
        bucket="SPOT",
        released_principal=300.0,
        realized_pnl=45.0,
        fees_usdt=1.5,
        funding_usdt=0.5,
    )
    assert state.spot_usdt_available == pytest.approx(993.0)

    # Chặn COIN_ROTATOR thao tác ngăn FUTURES
    rotator = create_project_state("PRJ_ROT", "Rotator", 500.0, project_type="COIN_ROTATOR")
    with pytest.raises(ValueError, match="COIN_ROTATOR"):
        apply_cash_adjustment(rotator, "TOPUP", "FUTURES", 50.0)

    # Chặn reserve khi không ACTIVE
    paused = transition_status(state, "PAUSED")
    with pytest.raises(ValueError, match="PAUSED"):
        reserve_bucket_funds(paused, "SPOT", 10.0)


def test_transition_status_lifecycle_and_open_trades_guard() -> None:
    state = create_project_state("PRJ_LC", "Lifecycle", 1000.0)

    paused = transition_status(state, "PAUSED")
    assert paused.status == "PAUSED"

    resumed = transition_status(paused, "ACTIVE")
    assert resumed.status == "ACTIVE"

    closing = transition_status(resumed, "CLOSING")
    assert closing.status == "CLOSING"

    # Chặn ARCHIVED khi còn lệnh mở
    with pytest.raises(ValueError, match="open trade"):
        transition_status(closing, "ARCHIVED", open_trades_count=1)

    archived = transition_status(closing, "ARCHIVED", open_trades_count=0)
    assert archived.status == "ARCHIVED"

    # ARCHIVED là trạng thái cuối
    with pytest.raises(ValueError):
        transition_status(archived, "ACTIVE")


def test_compute_updated_lot() -> None:
    qty, avg = compute_updated_lot(0.0, 0.0, "buy", 100.0, 0.5)
    assert qty == pytest.approx(100.0)
    assert avg == pytest.approx(0.5)

    qty, avg = compute_updated_lot(qty, avg, "buy", 100.0, 0.7)
    assert qty == pytest.approx(200.0)
    assert avg == pytest.approx(0.6)

    qty, avg = compute_updated_lot(qty, avg, "sell", 50.0, 0.8)
    assert qty == pytest.approx(150.0)
    assert avg == pytest.approx(0.6)

    with pytest.raises(ValueError):
        compute_updated_lot(qty, avg, "sell", 200.0, 0.8)

    qty, avg = compute_updated_lot(qty, avg, "sell", 150.0, 0.9)
    assert qty == 0.0
    assert avg == 0.0


def test_check_ledger_drift_thresholds() -> None:
    ok = check_ledger_drift(expected_usdt=1000.0, actual_usdt=1000.5)
    assert not ok.drifted
    assert not ok.should_pause

    abs_drift = check_ledger_drift(expected_usdt=1000.0, actual_usdt=1001.5)
    assert abs_drift.drifted
    assert abs_drift.should_pause
    assert abs_drift.diff_usdt == pytest.approx(1.5)

    # Với quỹ nhỏ 100 USDT, lệch 0.6 USDT < $1 nhưng = 0.6% > 0.5% -> vẫn PAUSED
    rel_drift = check_ledger_drift(expected_usdt=100.0, actual_usdt=99.4)
    assert rel_drift.drifted
    assert rel_drift.should_pause
    assert rel_drift.diff_pct == pytest.approx(0.006)


def test_project_repo_async_end_to_end(tmp_path: Path) -> None:
    async def _run() -> None:
        engine = create_async_db_engine(db_path=tmp_path / "test_project_repo.db")
        await init_db(engine)
        factory = create_session_factory(engine)

        try:
            async with session_scope(factory) as session:
                prj = await create_project(
                    session,
                    project_id="PRJ_E2E",
                    name="E2E Vault",
                    initial_capital=1000.0,
                )
                assert prj.spot_usdt_available == pytest.approx(750.0)
                assert prj.futures_usdt_available == pytest.approx(250.0)

                events = list(
                    (
                        await session.execute(
                            select(LedgerEvent).where(LedgerEvent.project_id == "PRJ_E2E")
                        )
                    ).scalars().all()
                )
                assert len(events) == 2
                assert all(e.note == INITIAL_CAPITAL_NOTE for e in events)

            async with session_scope(factory) as session:
                fetched = await get_project(session, "PRJ_E2E")
                assert fetched is not None
                assert len(await list_projects(session, status="ACTIVE")) == 1

                # Nạp thêm 500 vào SPOT
                prj, ev = await adjust_project_capital(
                    session, "PRJ_E2E", "TOPUP", "SPOT", 500.0, note="mid topup"
                )
                assert prj.spot_usdt_available == pytest.approx(1250.0)
                assert ev.amount_usdt == pytest.approx(500.0)

                # Upsert ProjectLot mua 2 lần rồi bán 1 phần
                lot = await upsert_project_lot(session, "PRJ_E2E", "ADA", "buy", 100.0, 0.5)
                assert lot.qty == pytest.approx(100.0)
                lot = await upsert_project_lot(session, "PRJ_E2E", "ada", "buy", 100.0, 0.7)
                assert lot.qty == pytest.approx(200.0)
                assert lot.avg_cost_usdt == pytest.approx(0.6)
                lot = await upsert_project_lot(session, "PRJ_E2E", "ADA", "sell", 50.0, 0.8)
                assert lot.qty == pytest.approx(150.0)
                assert lot.avg_cost_usdt == pytest.approx(0.6)

                # Thêm 1 lệnh OPEN và 1 lệnh CLOSED
                now = datetime.now(timezone.utc)
                open_trade = Trade(
                    project_id="PRJ_E2E",
                    symbol="ADA/USDT",
                    side="long",
                    market_type="SPOT",
                    status="OPEN",
                    entry_price=0.6,
                    sl_price=0.55,
                    tp2_price=0.75,
                    target_qty=100.0,
                    opened_at=now,
                )
                closed_trade = Trade(
                    project_id="PRJ_E2E",
                    symbol="BTC/USDT",
                    side="long",
                    market_type="SPOT",
                    status="CLOSED",
                    entry_price=60000.0,
                    sl_price=59000.0,
                    tp2_price=63000.0,
                    target_qty=0.01,
                    net_pnl_usdt=150.0,
                    net_pnl_r=1.5,
                    opened_at=now - timedelta(hours=2),
                    closed_at=now + timedelta(minutes=5),
                )
                session.add_all([open_trade, closed_trade])
                await session.flush()

                # Chuyển sang CLOSING được, nhưng ARCHIVED phải bị chặn do còn lệnh OPEN
                await set_project_status(session, "PRJ_E2E", "CLOSING")
                with pytest.raises(ValueError, match="open trade"):
                    await set_project_status(session, "PRJ_E2E", "ARCHIVED")

                # Đóng lệnh OPEN rồi ARCHIVED thành công
                open_trade.status = "CLOSED"
                open_trade.net_pnl_usdt = -50.0
                open_trade.net_pnl_r = -0.5
                open_trade.closed_at = now + timedelta(minutes=10)
                await session.flush()

                archived = await set_project_status(session, "PRJ_E2E", "ARCHIVED")
                assert archived.status == "ARCHIVED"

                # Kiểm tra analytics không cộng đôi INITIAL_CAPITAL
                metrics, curve = await get_project_analytics(session, "PRJ_E2E")
                assert metrics.total_trades == 2
                assert metrics.wins == 1
                assert metrics.losses == 1
                assert metrics.net_pnl_usdt == pytest.approx(100.0)
                assert metrics.net_contributions_usdt == pytest.approx(1500.0)
                assert metrics.current_equity_usdt == pytest.approx(1600.0)
                assert len(curve) >= 4
        finally:
            await engine.dispose()

    asyncio.run(_run())
