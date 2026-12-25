"""Unit tests cho src/core/analytics.py (TWR ROI không méo, Max DD, PF, Buy & Hold)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math

import pytest

from src.core.analytics import (
    CashFlowSample,
    TradeSample,
    build_equity_curve,
    compare_vs_buy_hold,
    compute_project_metrics,
)


def test_topup_and_withdraw_do_not_distort_twr_or_drawdown() -> None:
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)

    # Kịch bản:
    # Bắt đầu: 1000 USDT
    # t+1d: Lệnh 1 lãi +100 (+10%) -> equity=1100, TWR=1.10, DD=0%
    # t+2d: Nạp lớn TOPUP +5000 -> equity=6100, TWR giữ nguyên 1.10, DD=0%
    # t+3d: Rút lớn WITHDRAW -4000 -> equity=2100, TWR giữ nguyên 1.10, DD=0% (không DD giả!)
    # t+4d: Lệnh 2 lãi +210 (+10% trên 2100) -> equity=2310, TWR=1.21 (+21%), DD=0%
    trades = [
        TradeSample(closed_at=t0 + timedelta(days=1), net_pnl_usdt=100.0, net_pnl_r=1.0),
        TradeSample(closed_at=t0 + timedelta(days=4), net_pnl_usdt=210.0, net_pnl_r=2.0),
    ]
    cash_flows = [
        CashFlowSample(created_at=t0 + timedelta(days=2), amount_usdt=5000.0),
        CashFlowSample(created_at=t0 + timedelta(days=3), amount_usdt=-4000.0),
    ]

    curve = build_equity_curve(1000.0, trades, cash_flows, start_ts=t0)
    assert len(curve) == 5
    # Tại điểm TOPUP và WITHDRAW, twr_index vẫn là 1.10 và drawdown_pct = 0.0
    assert curve[2].equity_usdt == pytest.approx(6100.0)
    assert curve[2].twr_index == pytest.approx(1.10)
    assert curve[2].drawdown_pct == pytest.approx(0.0)

    assert curve[3].equity_usdt == pytest.approx(2100.0)
    assert curve[3].twr_index == pytest.approx(1.10)
    assert curve[3].drawdown_pct == pytest.approx(0.0)

    metrics = compute_project_metrics(1000.0, trades, cash_flows)
    assert metrics.twr_roi_pct == pytest.approx(21.0)
    assert metrics.max_drawdown_pct == pytest.approx(0.0)
    assert metrics.net_contributions_usdt == pytest.approx(2000.0)
    assert metrics.current_equity_usdt == pytest.approx(2310.0)
    assert metrics.profit_factor == math.inf
    assert metrics.avg_r == pytest.approx(1.5)


def test_topup_does_not_hide_real_drawdown_and_metrics() -> None:
    t0 = datetime(2026, 2, 1, tzinfo=timezone.utc)
    # Bắt đầu 1000 -> thua -200 (-20%, TWR=0.80, DD=20%) -> nạp +1000 (TWR vẫn 0.80, DD vẫn 20%)
    # -> thắng +360 trên 1800 (+20%, TWR=0.96, DD=4%)
    trades = [
        TradeSample(closed_at=t0 + timedelta(days=1), net_pnl_usdt=-200.0, net_pnl_r=-1.0),
        TradeSample(closed_at=t0 + timedelta(days=3), net_pnl_usdt=360.0, net_pnl_r=1.8),
    ]
    cash_flows = [
        CashFlowSample(created_at=t0 + timedelta(days=2), amount_usdt=1000.0),
    ]

    metrics = compute_project_metrics(1000.0, trades, cash_flows)
    assert metrics.total_trades == 2
    assert metrics.wins == 1
    assert metrics.losses == 1
    assert metrics.win_rate_pct == pytest.approx(50.0)
    assert metrics.profit_factor == pytest.approx(360.0 / 200.0)
    assert metrics.net_pnl_usdt == pytest.approx(160.0)
    assert metrics.avg_r == pytest.approx(0.4)
    assert metrics.max_drawdown_pct == pytest.approx(20.0)
    assert metrics.twr_roi_pct == pytest.approx(-4.0)


def test_empty_trades_metrics_and_compare_vs_buy_hold() -> None:
    metrics = compute_project_metrics(1000.0, trades=[])
    assert metrics.total_trades == 0
    assert metrics.profit_factor == 0.0
    assert metrics.win_rate_pct == 0.0
    assert metrics.twr_roi_pct == 0.0

    t0 = datetime(2026, 3, 1, tzinfo=timezone.utc)
    trades = [TradeSample(closed_at=t0 + timedelta(days=1), net_pnl_usdt=250.0, net_pnl_r=2.5)]
    curve = build_equity_curve(1000.0, trades, start_ts=t0)
    bench = [
        (t0, 50000.0),
        (t0 + timedelta(days=1), 55000.0),
    ]

    comp = compare_vs_buy_hold(curve, bench)
    assert comp["strategy_roi_pct"] == pytest.approx(25.0)
    assert comp["buy_hold_roi_pct"] == pytest.approx(10.0)
    assert comp["alpha_pct"] == pytest.approx(15.0)

    # Chuỗi rỗng hoặc < 2 điểm trả về 0.0 an toàn
    comp_empty = compare_vs_buy_hold([], [(t0, 50000.0)])
    assert comp_empty == {
        "strategy_roi_pct": 0.0,
        "buy_hold_roi_pct": 0.0,
        "alpha_pct": 0.0,
    }
