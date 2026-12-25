"""Tầng lưu trữ bất đồng bộ (Repository) cho Project, LedgerEvent và ProjectLot."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.analytics import (
    CashFlowSample,
    EquityPoint,
    ProjectMetrics,
    TradeSample,
    build_equity_curve,
    compute_project_metrics,
)
from src.core.project_manager import (
    ACTIVE_TRADE_STATUSES,
    INITIAL_CAPITAL_NOTE,
    ProjectState,
    apply_cash_adjustment,
    compute_updated_lot,
    create_project_state,
    transition_status,
)
from src.database.orm_models import LedgerEvent, Project, ProjectLot, Trade


def _to_project_state(project: Project) -> ProjectState:
    return ProjectState(
        id=project.id,
        name=project.name,
        project_type=project.project_type,
        status=project.status,
        compound_mode=project.compound_mode,
        initial_capital=project.initial_capital,
        spot_usdt_available=project.spot_usdt_available,
        futures_usdt_available=project.futures_usdt_available,
        spot_ratio=project.spot_ratio,
        futures_ratio=project.futures_ratio,
        exchange=project.exchange,
        is_paper=project.is_paper,
    )


async def create_project(
    session: AsyncSession,
    project_id: str,
    name: str,
    initial_capital: float,
    project_type: str = "USDT_TRADE",
    compound_mode: str = "COMPOUND",
    spot_ratio: float = 0.75,
    futures_ratio: float = 0.25,
    exchange: str = "binance",
    is_paper: bool = True,
) -> Project:
    """Tạo mới Project kèm các bút toán TOPUP khởi tạo cho từng ngăn vốn > 0."""
    state = create_project_state(
        project_id=project_id,
        name=name,
        initial_capital=initial_capital,
        project_type=project_type,
        compound_mode=compound_mode,
        spot_ratio=spot_ratio,
        futures_ratio=futures_ratio,
        exchange=exchange,
        is_paper=is_paper,
    )

    project = Project(
        id=state.id,
        name=state.name,
        project_type=state.project_type,
        status=state.status,
        compound_mode=state.compound_mode,
        initial_capital=state.initial_capital,
        spot_usdt_available=state.spot_usdt_available,
        futures_usdt_available=state.futures_usdt_available,
        spot_ratio=state.spot_ratio,
        futures_ratio=state.futures_ratio,
        exchange=state.exchange,
        is_paper=state.is_paper,
    )
    session.add(project)
    await session.flush()

    if state.spot_usdt_available > 0.0:
        session.add(
            LedgerEvent(
                project_id=project.id,
                event_type="TOPUP",
                bucket="SPOT",
                amount_usdt=state.spot_usdt_available,
                note=INITIAL_CAPITAL_NOTE,
            )
        )
    if state.futures_usdt_available > 0.0:
        session.add(
            LedgerEvent(
                project_id=project.id,
                event_type="TOPUP",
                bucket="FUTURES",
                amount_usdt=state.futures_usdt_available,
                note=INITIAL_CAPITAL_NOTE,
            )
        )

    await session.flush()
    return project


async def get_project(
    session: AsyncSession,
    project_id: str,
) -> Optional[Project]:
    """Lấy dự án theo project_id."""
    return await session.get(Project, project_id)


async def list_projects(
    session: AsyncSession,
    status: Optional[str] = None,
) -> list[Project]:
    """Liệt kê danh sách dự án, tùy chọn lọc theo trạng thái."""
    stmt = select(Project).order_by(Project.created_at.asc())
    if status is not None:
        stmt = stmt.where(Project.status == status.strip().upper())
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def set_project_status(
    session: AsyncSession,
    project_id: str,
    target_status: str,
) -> Project:
    """Chuyển trạng thái dự án sau khi kiểm tra số lệnh đang mở trong DB."""
    project = await session.get(Project, project_id)
    if project is None:
        raise ValueError(f"Project not found: {project_id!r}")

    count_stmt = (
        select(func.count(Trade.id))
        .where(Trade.project_id == project_id)
        .where(Trade.status.in_(ACTIVE_TRADE_STATUSES))
    )
    open_trades_count = int((await session.execute(count_stmt)).scalar_one() or 0)

    next_state = transition_status(
        state=_to_project_state(project),
        target_status=target_status,
        open_trades_count=open_trades_count,
    )
    project.status = next_state.status
    await session.flush()
    return project


async def adjust_project_capital(
    session: AsyncSession,
    project_id: str,
    action: str,
    bucket: str,
    amount_usdt: float,
    note: str = "",
) -> tuple[Project, LedgerEvent]:
    """Nạp (TOPUP) hoặc rút (WITHDRAW) tiền vào đúng ngăn cách ly và ghi LedgerEvent."""
    project = await session.get(Project, project_id)
    if project is None:
        raise ValueError(f"Project not found: {project_id!r}")

    next_state, delta = apply_cash_adjustment(
        state=_to_project_state(project),
        action=action,
        bucket=bucket,
        amount_usdt=amount_usdt,
        note=note,
    )

    project.spot_usdt_available = next_state.spot_usdt_available
    project.futures_usdt_available = next_state.futures_usdt_available

    ledger_event = LedgerEvent(
        project_id=delta.project_id,
        event_type=delta.event_type,
        bucket=delta.bucket,
        amount_usdt=delta.amount_usdt,
        note=delta.note,
    )
    session.add(ledger_event)
    await session.flush()
    return project, ledger_event


async def upsert_project_lot(
    session: AsyncSession,
    project_id: str,
    asset: str,
    side: str,
    fill_qty: float,
    fill_price: float,
) -> ProjectLot:
    """Tạo mới hoặc cập nhật tồn kho coin tách lô của dự án."""
    asset_norm = asset.strip().upper()
    if not asset_norm:
        raise ValueError("asset must be a non-empty string.")

    stmt = select(ProjectLot).where(
        ProjectLot.project_id == project_id,
        ProjectLot.asset == asset_norm,
    )
    lot = (await session.execute(stmt)).scalar_one_or_none()

    current_qty = lot.qty if lot is not None else 0.0
    current_avg_cost = lot.avg_cost_usdt if lot is not None else 0.0
    new_qty, new_avg_cost = compute_updated_lot(
        current_qty=current_qty,
        current_avg_cost=current_avg_cost,
        side=side,
        fill_qty=fill_qty,
        fill_price=fill_price,
    )

    if lot is None:
        lot = ProjectLot(
            project_id=project_id,
            asset=asset_norm,
            qty=new_qty,
            avg_cost_usdt=new_avg_cost,
        )
        session.add(lot)
    else:
        lot.qty = new_qty
        lot.avg_cost_usdt = new_avg_cost

    await session.flush()
    return lot


async def get_project_analytics(
    session: AsyncSession,
    project_id: str,
) -> tuple[ProjectMetrics, list[EquityPoint]]:
    """Tổng hợp chỉ số hiệu suất và đường cong vốn TWR cho dự án từ dữ liệu DB."""
    project = await session.get(Project, project_id)
    if project is None:
        raise ValueError(f"Project not found: {project_id!r}")

    trades_stmt = (
        select(Trade)
        .where(
            Trade.project_id == project_id,
            Trade.status == "CLOSED",
            Trade.closed_at.is_not(None),
            Trade.net_pnl_usdt.is_not(None),
        )
        .order_by(Trade.closed_at.asc())
    )
    closed_trades = list((await session.execute(trades_stmt)).scalars().all())
    trade_samples = [
        TradeSample(
            closed_at=t.closed_at,  # type: ignore[arg-type]
            net_pnl_usdt=float(t.net_pnl_usdt),  # type: ignore[arg-type]
            net_pnl_r=float(t.net_pnl_r) if t.net_pnl_r is not None else 0.0,
        )
        for t in closed_trades
    ]

    cf_stmt = (
        select(LedgerEvent)
        .where(
            LedgerEvent.project_id == project_id,
            LedgerEvent.event_type.in_(("TOPUP", "WITHDRAW")),
            LedgerEvent.note != INITIAL_CAPITAL_NOTE,
        )
        .order_by(LedgerEvent.created_at.asc())
    )
    cf_events = list((await session.execute(cf_stmt)).scalars().all())
    cash_flow_samples = [
        CashFlowSample(
            created_at=ev.created_at,
            amount_usdt=float(ev.amount_usdt),
        )
        for ev in cf_events
    ]

    curve = build_equity_curve(
        initial_capital=project.initial_capital,
        trades=trade_samples,
        cash_flows=cash_flow_samples,
        start_ts=project.created_at,
    )
    metrics = compute_project_metrics(
        initial_capital=project.initial_capital,
        trades=trade_samples,
        cash_flows=cash_flow_samples,
    )
    return metrics, curve
