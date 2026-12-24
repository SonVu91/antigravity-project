"""Kiểm thử offline cho src/backtest/validator.py (task_07)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from src.backtest.sd_backtester import BacktestConfig, BacktestReport, BacktestTrade
from src.backtest.validator import (
    MAX_DRAWDOWN_PCT,
    MAX_MC_P95_DD_PCT,
    MIN_PROFIT_FACTOR,
    MIN_TRADES,
    MonteCarloResult,
    WalkForwardResult,
    evaluate_acceptance,
    monte_carlo_simulation,
    sensitivity_analysis,
    walk_forward_validate,
)


def _make_trade(net_pnl: float, idx: int = 0) -> BacktestTrade:
    ts = pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=4 * idx)
    return BacktestTrade(
        symbol="BTC/USDT",
        timeframe="4h",
        engine="SD",
        side="long",
        market_type="SPOT",
        mode="SD_LIMIT",
        tp_mode="SPLIT_TP",
        entry_ts=ts,
        exit_ts=ts + pd.Timedelta(hours=4),
        entry_price=100.0,
        exit_price=101.0 if net_pnl >= 0 else 99.0,
        sl=98.0,
        tp1=102.0,
        tp2=104.0,
        coin_size=1.0,
        notional=100.0,
        effective_leverage=1,
        risk_usdt=10.0,
        gross_pnl_usdt=net_pnl,
        fees_usdt=0.0,
        funding_usdt=0.0,
        net_pnl_usdt=net_pnl,
        net_pnl_r=net_pnl / 10.0,
        exit_reason="TP2" if net_pnl >= 0 else "SL",
    )


def _make_report(
    *,
    total_trades: int = MIN_TRADES,
    profit_factor: float = MIN_PROFIT_FACTOR,
    max_drawdown_pct: float = MAX_DRAWDOWN_PCT - 1.0,
) -> BacktestReport:
    return BacktestReport(
        trades=[],
        equity_curve=[],
        initial_capital=1000.0,
        final_equity=1250.0,
        total_return_pct=25.0,
        total_trades=total_trades,
        win_rate_pct=55.0,
        profit_factor=profit_factor,
        max_drawdown_pct=max_drawdown_pct,
        avg_r=0.4,
        blocked_counts={},
    )


def _make_mc(p95_dd_pct: float = MAX_MC_P95_DD_PCT - 1.0) -> MonteCarloResult:
    return MonteCarloResult(
        n_runs=1000,
        median_dd_pct=max(0.0, p95_dd_pct - 5.0),
        p95_dd_pct=p95_dd_pct,
        p99_dd_pct=p95_dd_pct + 2.0,
        median_return_pct=25.0,
        profitable_runs_pct=98.0,
    )


def _make_synthetic_ohlcv(n_bars: int = 160, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2025-01-01", periods=n_bars, freq="4h", tz="UTC")
    base = 100.0 + np.cumsum(rng.normal(0.05, 0.8, size=n_bars))
    base = np.maximum(base, 10.0)
    opens = base + rng.normal(0.0, 0.2, size=n_bars)
    closes = base + rng.normal(0.0, 0.2, size=n_bars)
    highs = np.maximum(opens, closes) + np.abs(rng.normal(0.4, 0.2, size=n_bars))
    lows = np.maximum(0.5, np.minimum(opens, closes) - np.abs(rng.normal(0.4, 0.2, size=n_bars)))
    vols = rng.uniform(500.0, 2000.0, size=n_bars)
    return pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "volume": vols},
        index=idx,
    )


def test_monte_carlo_empty_trades():
    res = monte_carlo_simulation([], initial_capital=1000.0, n_runs=1000, seed=42)
    assert res.n_runs == 1000
    assert res.median_dd_pct == 0.0
    assert res.p95_dd_pct == 0.0
    assert res.p99_dd_pct == 0.0
    assert res.median_return_pct == 0.0
    assert res.profitable_runs_pct == 0.0


def test_monte_carlo_deterministic_and_percentile_order():
    pnls = [25.0, -12.0, 18.0, -10.0, -8.0, 30.0, 15.0, -15.0, 22.0, -9.0] * 3
    trades = [_make_trade(p, i) for i, p in enumerate(pnls)]

    r1 = monte_carlo_simulation(trades, initial_capital=1000.0, n_runs=500, seed=123)
    r2 = monte_carlo_simulation(trades, initial_capital=1000.0, n_runs=500, seed=123)

    assert r1 == r2
    assert r1.n_runs == 500
    assert 0.0 <= r1.median_dd_pct <= r1.p95_dd_pct <= r1.p99_dd_pct
    assert math.isclose(r1.median_return_pct, sum(pnls) / 1000.0 * 100.0, rel_tol=1e-9)
    assert r1.profitable_runs_pct == 100.0


def test_evaluate_acceptance_pass_all():
    wf_ok = WalkForwardResult(
        folds=[],
        total_oos_trades=40,
        oos_profit_factor=1.25,
        oos_return_pct=8.5,
        passed=True,
    )
    verdict = evaluate_acceptance(_make_report(), _make_mc(), wf=wf_ok)
    assert verdict.passed is True
    assert all(verdict.checks.values())
    assert set(verdict.checks.keys()) == {
        "min_trades",
        "profit_factor",
        "max_drawdown",
        "mc_p95_dd",
        "walk_forward",
    }
    assert "PASS" in verdict.summary


def test_evaluate_acceptance_fail_each_criterion():
    # 1. Thiếu lệnh (< 150)
    v_trades = evaluate_acceptance(_make_report(total_trades=149), _make_mc())
    assert v_trades.passed is False
    assert v_trades.checks["min_trades"] is False
    assert v_trades.checks["profit_factor"] is True

    # 2. PF thấp (< 1.35)
    v_pf = evaluate_acceptance(_make_report(profit_factor=1.34), _make_mc())
    assert v_pf.passed is False
    assert v_pf.checks["profit_factor"] is False

    # 3. Max DD >= 15%
    v_dd = evaluate_acceptance(_make_report(max_drawdown_pct=15.0), _make_mc())
    assert v_dd.passed is False
    assert v_dd.checks["max_drawdown"] is False

    # 4. MC p95 DD >= 20%
    v_mc = evaluate_acceptance(_make_report(), _make_mc(p95_dd_pct=20.0))
    assert v_mc.passed is False
    assert v_mc.checks["mc_p95_dd"] is False

    # 5. Walk-Forward âm
    wf_bad = WalkForwardResult(
        folds=[],
        total_oos_trades=20,
        oos_profit_factor=0.85,
        oos_return_pct=-4.2,
        passed=False,
    )
    v_wf = evaluate_acceptance(_make_report(), _make_mc(), wf=wf_bad)
    assert v_wf.passed is False
    assert v_wf.checks["walk_forward"] is False


def test_walk_forward_validate_runs_on_synthetic_data():
    df = _make_synthetic_ohlcv(n_bars=160)
    cfg = BacktestConfig(warmup_bars=25)
    res = walk_forward_validate(
        df,
        "BTC/USDT",
        "4h",
        n_folds=4,
        train_ratio=0.6,
        config=cfg,
    )
    assert len(res.folds) == 4
    assert [f.fold_idx for f in res.folds] == [0, 1, 2, 3]
    assert res.total_oos_trades == sum(f.trades for f in res.folds)
    assert isinstance(res.passed, bool)


def test_sensitivity_analysis_returns_expected_rows():
    df = _make_synthetic_ohlcv(n_bars=100)
    cfg = BacktestConfig(warmup_bars=25)
    grid = {
        "sl_buffer_atr": [0.1, 0.2],
        "min_net_rr": [1.6, 2.0, 2.4],
    }
    rows = sensitivity_analysis(df, "BTC/USDT", "4h", grid, base_config=cfg)
    assert len(rows) == 5
    assert [r.param_name for r in rows] == [
        "sl_buffer_atr",
        "sl_buffer_atr",
        "min_net_rr",
        "min_net_rr",
        "min_net_rr",
    ]
    assert [r.param_value for r in rows] == [0.1, 0.2, 1.6, 2.0, 2.4]
