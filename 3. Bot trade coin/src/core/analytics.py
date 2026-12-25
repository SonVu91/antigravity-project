"""Module thống kê hiệu suất dự án và Time-Weighted Return (TWR) thuần toán học."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Optional, Sequence


@dataclass
class TradeSample:
    """Mẫu lệnh đã đóng để dựng đường cong vốn và thống kê."""

    closed_at: datetime
    net_pnl_usdt: float
    net_pnl_r: float


@dataclass
class CashFlowSample:
    """Mẫu dòng tiền nạp/rút (dương = TOPUP, âm = WITHDRAW)."""

    created_at: datetime
    amount_usdt: float


@dataclass
class EquityPoint:
    """Một điểm trên đường cong vốn kèm chỉ số TWR và Drawdown không méo."""

    ts: datetime
    equity_usdt: float
    twr_index: float
    drawdown_pct: float


@dataclass
class ProjectMetrics:
    """Các chỉ số hiệu suất tổng hợp của một dự án."""

    total_trades: int
    wins: int
    losses: int
    win_rate_pct: float
    profit_factor: float
    net_pnl_usdt: float
    avg_r: float
    max_drawdown_pct: float
    twr_roi_pct: float
    net_contributions_usdt: float
    current_equity_usdt: float


def _normalize_ts(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def build_equity_curve(
    initial_capital: float,
    trades: Sequence[TradeSample],
    cash_flows: Sequence[CashFlowSample] = (),
    start_ts: Optional[datetime] = None,
) -> list[EquityPoint]:
    """Dựng chuỗi EquityPoint theo Time-Weighted Return để nạp/rút không làm méo ROI & DD."""
    if initial_capital < 0.0:
        raise ValueError("initial_capital must be >= 0.")

    # Mỗi phần tử: (ts_utc, priority, seq, kind, value)
    # priority=0 cho cash_flow, priority=1 cho trade để nhất quán khi trùng mốc thời gian.
    events: list[tuple[datetime, int, int, str, float]] = []
    seq = 0
    for cf in cash_flows:
        events.append((_normalize_ts(cf.created_at), 0, seq, "cash_flow", float(cf.amount_usdt)))
        seq += 1
    for tr in trades:
        events.append((_normalize_ts(tr.closed_at), 1, seq, "trade", float(tr.net_pnl_usdt)))
        seq += 1

    events.sort(key=lambda item: (item[0], item[1], item[2]))

    if start_ts is not None:
        origin_ts = _normalize_ts(start_ts)
    elif events:
        origin_ts = events[0][0]
    else:
        origin_ts = datetime.now(timezone.utc)

    equity = float(initial_capital)
    twr_index = 1.0
    peak_twr = 1.0

    curve: list[EquityPoint] = [
        EquityPoint(
            ts=origin_ts,
            equity_usdt=equity,
            twr_index=twr_index,
            drawdown_pct=0.0,
        )
    ]

    for ev_ts, _prio, _seq, kind, value in events:
        if kind == "cash_flow":
            equity = equity + value
            drawdown_pct = ((peak_twr - twr_index) / peak_twr * 100.0) if peak_twr > 0.0 else 0.0
        else:
            equity_before = equity
            equity_after = equity + value
            if equity_before > 0.0:
                period_factor = max(equity_after, 0.0) / equity_before
                twr_index *= period_factor
            equity = equity_after
            if twr_index > peak_twr:
                peak_twr = twr_index
            drawdown_pct = ((peak_twr - twr_index) / peak_twr * 100.0) if peak_twr > 0.0 else 0.0

        curve.append(
            EquityPoint(
                ts=ev_ts,
                equity_usdt=equity,
                twr_index=twr_index,
                drawdown_pct=drawdown_pct,
            )
        )

    return curve


def compute_project_metrics(
    initial_capital: float,
    trades: Sequence[TradeSample],
    cash_flows: Sequence[CashFlowSample] = (),
    current_equity: Optional[float] = None,
) -> ProjectMetrics:
    """Tính toán đầy đủ chỉ số hiệu suất dự án (TWR ROI, Max DD, PF, Win Rate, Avg R)."""
    total_trades = len(trades)
    wins = sum(1 for t in trades if t.net_pnl_usdt > 0.0)
    losses = sum(1 for t in trades if t.net_pnl_usdt < 0.0)
    win_rate_pct = (wins / total_trades * 100.0) if total_trades > 0 else 0.0

    gross_profit = sum(t.net_pnl_usdt for t in trades if t.net_pnl_usdt > 0.0)
    gross_loss = abs(sum(t.net_pnl_usdt for t in trades if t.net_pnl_usdt < 0.0))
    if gross_loss > 0.0:
        profit_factor = gross_profit / gross_loss
    elif gross_profit > 0.0:
        profit_factor = math.inf
    else:
        profit_factor = 0.0

    net_pnl_usdt = sum(t.net_pnl_usdt for t in trades)
    avg_r = (sum(t.net_pnl_r for t in trades) / total_trades) if total_trades > 0 else 0.0

    curve = build_equity_curve(
        initial_capital=initial_capital,
        trades=trades,
        cash_flows=cash_flows,
    )
    max_drawdown_pct = max((pt.drawdown_pct for pt in curve), default=0.0)
    twr_roi_pct = (curve[-1].twr_index - 1.0) * 100.0 if curve else 0.0
    net_contributions_usdt = float(initial_capital) + sum(cf.amount_usdt for cf in cash_flows)
    resolved_equity = float(current_equity) if current_equity is not None else curve[-1].equity_usdt

    return ProjectMetrics(
        total_trades=total_trades,
        wins=wins,
        losses=losses,
        win_rate_pct=win_rate_pct,
        profit_factor=profit_factor,
        net_pnl_usdt=net_pnl_usdt,
        avg_r=avg_r,
        max_drawdown_pct=max_drawdown_pct,
        twr_roi_pct=twr_roi_pct,
        net_contributions_usdt=net_contributions_usdt,
        current_equity_usdt=resolved_equity,
    )


def compare_vs_buy_hold(
    equity_curve: Sequence[EquityPoint],
    benchmark_series: Sequence[tuple[datetime, float]],
) -> dict[str, float]:
    """So sánh ROI chiến lược (theo TWR) với Buy & Hold benchmark."""
    strategy_roi_pct = (equity_curve[-1].twr_index - 1.0) * 100.0 if equity_curve else 0.0

    if len(benchmark_series) >= 2:
        sorted_bench = sorted(benchmark_series, key=lambda pair: _normalize_ts(pair[0]))
        start_price = float(sorted_bench[0][1])
        end_price = float(sorted_bench[-1][1])
        if start_price > 0.0:
            buy_hold_roi_pct = ((end_price - start_price) / start_price) * 100.0
        else:
            buy_hold_roi_pct = 0.0
    else:
        buy_hold_roi_pct = 0.0

    return {
        "strategy_roi_pct": strategy_roi_pct,
        "buy_hold_roi_pct": buy_hold_roi_pct,
        "alpha_pct": strategy_roi_pct - buy_hold_roi_pct,
    }
