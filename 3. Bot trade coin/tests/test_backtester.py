"""Unit test cho bộ Backtest 2 Tầng (src/backtest/sd_backtester.py) - không gọi mạng."""
from __future__ import annotations

import math
from typing import List

import numpy as np
import pandas as pd
import pytest

from src.backtest import (
    BacktestConfig,
    BacktestTrade,
    run_portfolio_backtest,
    run_single_pair_backtest,
    summarize_report,
)
from src.backtest import sd_backtester as bt
from src.core.analysis import Analysis
from src.core.models import Signal
from src.core.risk_manager import breakeven_price


def _make_ohlcv(
    prices: List[tuple[float, float, float, float]],
    start: str = "2026-01-01 00:00:00+00:00",
    freq: str = "4h",
) -> pd.DataFrame:
    idx = pd.date_range(start=start, periods=len(prices), freq=freq, tz="UTC")
    df = pd.DataFrame(prices, columns=["open", "high", "low", "close"], index=idx)
    df["volume"] = 1000.0
    return df


def _dummy_trade(net_pnl_usdt: float, net_pnl_r: float, symbol: str = "BTC/USDT") -> BacktestTrade:
    return BacktestTrade(
        symbol=symbol,
        timeframe="4h",
        engine="SD",
        side="long",
        market_type="SPOT",
        mode="ZONE",
        tp_mode="SPLIT_TP",
        entry_ts=pd.Timestamp("2026-01-01 00:00:00+00:00"),
        exit_ts=pd.Timestamp("2026-01-01 04:00:00+00:00"),
        entry_price=100.0,
        exit_price=105.0 if net_pnl_usdt > 0 else 95.0,
        sl=95.0,
        tp1=105.0,
        tp2=110.0,
        coin_size=2.0,
        notional=200.0,
        effective_leverage=1,
        risk_usdt=10.0,
        gross_pnl_usdt=net_pnl_usdt,
        fees_usdt=0.0,
        funding_usdt=0.0,
        net_pnl_usdt=net_pnl_usdt,
        net_pnl_r=net_pnl_r,
        exit_reason="TP2" if net_pnl_usdt > 0 else "SL",
    )


def test_summarize_report_metrics() -> None:
    trades = [
        _dummy_trade(30.0, 3.0),
        _dummy_trade(-10.0, -1.0),
        _dummy_trade(20.0, 2.0),
        _dummy_trade(-10.0, -1.0),
    ]
    curve = [
        (pd.Timestamp("2026-01-01", tz="UTC"), 1000.0),
        (pd.Timestamp("2026-01-02", tz="UTC"), 1200.0),
        (pd.Timestamp("2026-01-03", tz="UTC"), 1020.0),  # DD = (1200-1020)/1200 = 15%
        (pd.Timestamp("2026-01-04", tz="UTC"), 1030.0),
    ]
    rep = summarize_report(trades, curve, initial_capital=1000.0, blocked_counts={"exposure": 2})

    assert rep.total_trades == 4
    assert rep.win_rate_pct == pytest.approx(50.0)
    assert rep.profit_factor == pytest.approx(50.0 / 20.0)
    assert rep.max_drawdown_pct == pytest.approx(15.0)
    assert rep.avg_r == pytest.approx(0.75)
    assert rep.final_equity == pytest.approx(1030.0)
    assert rep.total_return_pct == pytest.approx(3.0)
    assert rep.blocked_counts == {"exposure": 2}

    # Chỉ có lệnh thắng -> profit_factor == inf
    rep_all_win = summarize_report([_dummy_trade(25.0, 2.5)], [], initial_capital=1000.0)
    assert math.isinf(rep_all_win.profit_factor)
    assert rep_all_win.win_rate_pct == pytest.approx(100.0)

    # Không có lệnh -> profit_factor == 0.0
    rep_empty = summarize_report([], [], initial_capital=1000.0)
    assert rep_empty.profit_factor == 0.0
    assert rep_empty.total_trades == 0
    assert rep_empty.avg_r == 0.0


def test_split_tp_with_ltf_tp2_and_tp1_be() -> None:
    cfg = BacktestConfig(
        fee_maker=0.0008,
        fee_taker=0.001,
        slippage_sl=0.0005,
        funding_rate_8h=0.0001,
    )

    def _make_open_long() -> bt._OpenPosition:
        entry = 100.0
        sl = 95.0
        coin_size = 2.0
        risk_dist = (entry - sl) + entry * cfg.fee_maker + sl * (cfg.fee_taker + cfg.slippage_sl)
        return bt._OpenPosition(
            symbol="BTC/USDT",
            timeframe="4h",
            engine="SD",
            side="long",
            market_type="SPOT",
            mode="ZONE",
            tp_mode="SPLIT_TP",
            entry_ts=pd.Timestamp("2026-01-01 00:00:00+00:00"),
            entry_price=entry,
            initial_sl=sl,
            current_sl=sl,
            tp1=105.0,
            tp2=110.0,
            coin_size=coin_size,
            remaining_size=coin_size,
            notional=coin_size * entry,
            required_margin=coin_size * entry,
            effective_leverage=1,
            risk_usdt=coin_size * risk_dist,
            risk_pct=1.0,
            fee_in_rate=cfg.fee_maker,
            entry_fee_usdt=coin_size * entry * cfg.fee_maker,
        )

    # Nhánh 1: LTF chạm TP1 ở nến 1 (60% @ 105, dời SL về BE), chạm TP2 ở nến 2 (40% @ 110)
    pos1 = _make_open_long()
    ltf_tp2 = _make_ohlcv(
        [
            (100.5, 106.0, 100.0, 105.5),  # chạm TP1 (105), chưa chạm TP2 (110)
            (105.5, 111.0, 104.0, 110.5),  # chạm TP2 (110)
        ],
        start="2026-01-01 04:00:00+00:00",
        freq="1h",
    )
    tr1 = bt._simulate_bar_exit(
        pos1,
        bar_high=111.0,
        bar_low=94.0,  # Nến 4h có râu quét SL, nhưng LTF chứng minh TP1/TP2 chạm trước!
        bar_ts=pd.Timestamp("2026-01-01 04:00:00+00:00"),
        config=cfg,
        ltf_bars=ltf_tp2,
    )
    assert tr1 is not None
    assert tr1.exit_reason == "TP2"
    expected_gross = 1.2 * (105.0 - 100.0) + 0.8 * (110.0 - 100.0)
    expected_fees = 2.0 * 100.0 * cfg.fee_maker + 1.2 * 105.0 * cfg.fee_maker + 0.8 * 110.0 * cfg.fee_maker
    assert tr1.gross_pnl_usdt == pytest.approx(expected_gross)
    assert tr1.fees_usdt == pytest.approx(expected_fees)
    assert tr1.funding_usdt == 0.0
    assert tr1.net_pnl_usdt == pytest.approx(expected_gross - expected_fees)

    # Nhánh 2: LTF chạm TP1 ở nến 1, sau đó quay đầu chạm BE ở nến 2 -> TP1_BE
    pos2 = _make_open_long()
    expected_be = breakeven_price(100.0, "long", cfg.fee_maker, cfg.fee_taker)
    ltf_be = _make_ohlcv(
        [
            (100.5, 105.5, 100.0, 104.5),  # chạm TP1 -> dời SL về BE
            (104.5, 104.8, 99.5, 100.0),   # rơi qua BE -> đóng 40% ở BE
        ],
        start="2026-01-01 04:00:00+00:00",
        freq="1h",
    )
    tr2 = bt._simulate_bar_exit(
        pos2,
        bar_high=105.5,
        bar_low=99.5,
        bar_ts=pd.Timestamp("2026-01-01 04:00:00+00:00"),
        config=cfg,
        ltf_bars=ltf_be,
    )
    assert tr2 is not None
    assert tr2.exit_reason == "TP1_BE"
    assert pos2.current_sl == pytest.approx(expected_be)
    # 40% đóng ở BE -> tổng lời ròng phải dương (từ chân 60% chốt TP1)
    assert tr2.net_pnl_usdt > 0.0


def test_conservative_sl_first_without_ltf() -> None:
    cfg = BacktestConfig(fee_maker=0.0008, fee_taker=0.001, slippage_sl=0.0005)
    pos = bt._OpenPosition(
        symbol="BTC/USDT",
        timeframe="4h",
        engine="SD",
        side="long",
        market_type="SPOT",
        mode="ZONE",
        tp_mode="SPLIT_TP",
        entry_ts=pd.Timestamp("2026-01-01 00:00:00+00:00"),
        entry_price=100.0,
        initial_sl=95.0,
        current_sl=95.0,
        tp1=105.0,
        tp2=110.0,
        coin_size=2.0,
        remaining_size=2.0,
        notional=200.0,
        required_margin=200.0,
        effective_leverage=1,
        risk_usdt=10.5,
        risk_pct=1.0,
        fee_in_rate=cfg.fee_maker,
        entry_fee_usdt=200.0 * cfg.fee_maker,
    )
    # Cùng 1 nến chạm cả SL (94 <= 95) và TP2 (112 >= 110), không có LTF -> bắt buộc SL chạm trước
    tr = bt._simulate_bar_exit(
        pos,
        bar_high=112.0,
        bar_low=94.0,
        bar_ts=pd.Timestamp("2026-01-01 04:00:00+00:00"),
        config=cfg,
        ltf_bars=None,
    )
    assert tr is not None
    assert tr.exit_reason == "SL"
    assert tr.exit_price == pytest.approx(95.0 * (1.0 - cfg.slippage_sl))
    assert tr.net_pnl_usdt < 0.0


def test_funding_rate_short_futures_vs_long_spot() -> None:
    cfg = BacktestConfig(funding_rate_8h=0.0002, fee_maker=0.0008, fee_taker=0.001)
    entry_ts = pd.Timestamp("2026-01-01 01:00:00+00:00")
    # Giữ qua 3 mốc Funding UTC: 08:00, 16:00 và 00:00 ngày hôm sau
    exit_ts = pd.Timestamp("2026-01-02 00:00:00+00:00")

    short_pos = bt._OpenPosition(
        symbol="BTC/USDT",
        timeframe="4h",
        engine="SD",
        side="short",
        market_type="FUTURES",
        mode="ZONE",
        tp_mode="SINGLE_TP",
        entry_ts=entry_ts,
        entry_price=100.0,
        initial_sl=105.0,
        current_sl=105.0,
        tp1=None,
        tp2=90.0,
        coin_size=3.0,
        remaining_size=3.0,
        notional=300.0,
        required_margin=100.0,
        effective_leverage=3,
        risk_usdt=15.0,
        risk_pct=1.0,
        fee_in_rate=cfg.fee_maker,
        entry_fee_usdt=300.0 * cfg.fee_maker,
    )
    short_trade = bt._finalize_trade(short_pos, exit_ts, 90.0, cfg.fee_maker, "TP", cfg)
    assert short_trade.funding_usdt == pytest.approx(300.0 * 0.0002 * 3)
    assert short_trade.net_pnl_usdt == pytest.approx(
        short_trade.gross_pnl_usdt - short_trade.fees_usdt - short_trade.funding_usdt
    )

    long_pos = bt._OpenPosition(
        symbol="BTC/USDT",
        timeframe="4h",
        engine="SD",
        side="long",
        market_type="SPOT",
        mode="ZONE",
        tp_mode="SINGLE_TP",
        entry_ts=entry_ts,
        entry_price=100.0,
        initial_sl=95.0,
        current_sl=95.0,
        tp1=None,
        tp2=110.0,
        coin_size=3.0,
        remaining_size=3.0,
        notional=300.0,
        required_margin=300.0,
        effective_leverage=1,
        risk_usdt=15.0,
        risk_pct=1.0,
        fee_in_rate=cfg.fee_maker,
        entry_fee_usdt=300.0 * cfg.fee_maker,
    )
    long_trade = bt._finalize_trade(long_pos, exit_ts, 110.0, cfg.fee_maker, "TP", cfg)
    assert long_trade.funding_usdt == 0.0


def test_single_pair_no_lookahead_and_single_position_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    # Tạo 30 nến 4h; warmup_bars=5
    bars = [(100.0, 101.0, 99.0, 100.0) for _ in range(30)]
    # Bar 8: chạm entry=100, Bar 12: chạm TP2=110
    bars[12] = (100.0, 111.0, 100.0, 110.0)
    # Bar 16: chạm entry=100, Bar 20: chạm SL=95
    bars[20] = (100.0, 100.5, 94.0, 95.0)
    df1 = _make_ohlcv(bars, freq="4h")

    # df2 giống hệt df1 đến bar 14, nhưng thay đổi mạnh dữ liệu tương lai từ bar 15 trở đi
    df2 = df1.copy()
    df2.iloc[15:, df2.columns.get_loc("high")] = 250.0
    df2.iloc[15:, df2.columns.get_loc("low")] = 50.0
    df2.iloc[15:, df2.columns.get_loc("close")] = 200.0

    observed_hist_lens: List[int] = []

    def _stub_analyze(df_hist, timeframe, symbol, **kwargs):
        observed_hist_lens.append(len(df_hist))
        # Kiểm chứng tuyệt đối không lookahead: bar cuối của df_hist luôn khớp index hiện tại
        sig = Signal(
            symbol=symbol,
            timeframe=timeframe,
            engine="SD",
            side="long",
            entry=100.0,
            sl=95.0,
            tp1=105.0,
            tp2=110.0,
            net_rr=2.0,
            grade="S",
            score=90,
            mode="ZONE",
            tp_mode="SINGLE_TP",
            quality_multiplier=1.0,
        )
        return Analysis(
            symbol=symbol,
            timeframe=timeframe,
            last_close=float(df_hist["close"].iloc[-1]),
            trend="bullish",
            signals=[sig],
            last_ts=df_hist.index[-1],
        )

    monkeypatch.setattr(bt.core_analysis, "analyze", _stub_analyze)
    cfg = BacktestConfig(warmup_bars=5, default_tp_mode="SINGLE_TP")

    rep1 = run_single_pair_backtest(df1, "BTC/USDT", "4h", config=cfg)
    rep2 = run_single_pair_backtest(df2, "BTC/USDT", "4h", config=cfg)

    assert len(rep1.trades) >= 2
    # Kiểm chứng không lookahead: lệnh đầu (đóng ở bar 12 < 15) phải giống hệt nhau giữa df1 và df2
    assert rep1.trades[0].entry_ts == rep2.trades[0].entry_ts
    assert rep1.trades[0].exit_ts == rep2.trades[0].exit_ts
    assert rep1.trades[0].net_pnl_usdt == pytest.approx(rep2.trades[0].net_pnl_usdt)

    # Kiểm chứng khóa tối đa 1 vị thế / 1 cặp: không bao giờ có 2 lệnh chồng lấn thời gian
    for prev_t, next_t in zip(rep1.trades, rep1.trades[1:]):
        assert next_t.entry_ts >= prev_t.exit_ts


def test_portfolio_correlation_cap_and_max_exposure(monkeypatch: pytest.MonkeyPatch) -> None:
    bars = [(100.0, 101.0, 99.0, 100.0) for _ in range(15)]
    pair_dfs = {
        "BTC/USDT": _make_ohlcv(bars, freq="4h"),
        "ADA/USDT": _make_ohlcv(bars, freq="4h"),
        "NIGHT/USDT": _make_ohlcv(bars, freq="4h"),
    }

    def _stub_deviation_long(df_hist, timeframe, symbol, **kwargs):
        # Chỉ bắn tín hiệu ở bar 5 (BOX_DEVIATION khớp ngay tại close=100)
        if len(df_hist) != 6:
            return Analysis(symbol, timeframe, 100.0, "bullish", signals=[])
        sig = Signal(
            symbol=symbol,
            timeframe=timeframe,
            engine="RANGE",
            side="long",
            entry=100.0,
            sl=97.0,
            tp1=None,
            tp2=112.0,
            net_rr=3.5,
            grade="S",
            score=90,
            mode="BOX_DEVIATION",
            tp_mode="SINGLE_TP",
            quality_multiplier=1.0,
        )
        return Analysis(symbol, timeframe, 100.0, "bullish", signals=[sig])

    monkeypatch.setattr(bt.core_analysis, "analyze", _stub_deviation_long)

    # 1. Kiểm Correlation Cap (2.0%): BTC (1.0%) + ADA (1.0%) mở thành công, NIGHT (0.5%) bị chặn
    cfg_corr = BacktestConfig(
        initial_capital=1000.0,
        spot_ratio=0.90,
        futures_ratio=0.10,
        warmup_bars=5,
        correlation_cap_pct=2.0,
        max_exposure_pct=75.0,
    )
    rep_corr = run_portfolio_backtest(
        pair_dfs,
        "4h",
        pair_risk_cfg={
            "BTC/USDT": {"risk_pct": 1.0, "max_alloc_pct": 25.0},
            "ADA/USDT": {"risk_pct": 1.0, "max_alloc_pct": 20.0},
            "NIGHT/USDT": {"risk_pct": 0.5, "max_alloc_pct": 10.0},
        },
        config=cfg_corr,
    )
    assert rep_corr.total_trades == 2
    assert rep_corr.blocked_counts.get("correlation", 0) >= 1

    # 2. Kiểm Max Exposure (75%): mỗi cặp alloc 30% (risk 0.5% để không chạm correlation cap),
    # 2 cặp đầu mở (60% exposure, còn 40% tiền ngăn Spot đủ cho cặp 3),
    # cặp thứ 3 đẩy tổng exposure lên 90% > 75% -> bị chặn exposure
    def _stub_tight_sl_long(df_hist, timeframe, symbol, **kwargs):
        if len(df_hist) != 6:
            return Analysis(symbol, timeframe, 100.0, "bullish", signals=[])
        sig = Signal(
            symbol=symbol,
            timeframe=timeframe,
            engine="RANGE",
            side="long",
            entry=100.0,
            sl=99.5,  # SL rất sát để raw_size > max_size (ép notional = 30% vốn)
            tp1=None,
            tp2=110.0,
            net_rr=10.0,
            grade="S",
            score=90,
            mode="BOX_DEVIATION",
            tp_mode="SINGLE_TP",
            quality_multiplier=1.0,
        )
        return Analysis(symbol, timeframe, 100.0, "bullish", signals=[sig])

    monkeypatch.setattr(bt.core_analysis, "analyze", _stub_tight_sl_long)
    cfg_exp = BacktestConfig(
        initial_capital=1000.0,
        spot_ratio=1.0,
        futures_ratio=0.0,
        warmup_bars=5,
        correlation_cap_pct=5.0,
        max_exposure_pct=75.0,
    )
    rep_exp = run_portfolio_backtest(
        pair_dfs,
        "4h",
        pair_risk_cfg={
            "BTC/USDT": {"risk_pct": 0.5, "max_alloc_pct": 30.0},
            "ADA/USDT": {"risk_pct": 0.5, "max_alloc_pct": 30.0},
            "NIGHT/USDT": {"risk_pct": 0.5, "max_alloc_pct": 30.0},
        },
        config=cfg_exp,
    )
    assert rep_exp.total_trades == 2
    assert rep_exp.blocked_counts.get("exposure", 0) >= 1


def test_portfolio_circuit_breaker_24h_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    # 25 nến 4h (100 giờ):
    # - Bar 5 mở lệnh 1 -> Bar 6 dính SL (-1R)
    # - Bar 7 mở lệnh 2 -> Bar 8 dính SL (-1R)
    # - Bar 9 mở lệnh 3 -> Bar 10 dính SL (-1R) => kích hoạt Circuit Breaker khóa 24h (đến Bar 16)
    # - Bar 12 bắn tín hiệu (trong vòng 24h) => PHẢI BỊ CHẶN (circuit_breaker)
    # - Bar 17 bắn tín hiệu (sau 24h) => ĐƯỢC PHÉP MỞ LẠI và ăn TP!
    bars = [(100.0, 101.0, 99.0, 100.0) for _ in range(25)]
    for sl_bar in (6, 8, 10):
        bars[sl_bar] = (100.0, 100.5, 94.0, 95.0)
    bars[19] = (100.0, 112.0, 99.5, 111.0)  # TP cho lệnh mở sau khi hết khóa 24h

    pair_dfs = {"BTC/USDT": _make_ohlcv(bars, freq="4h")}
    fire_bars = {5, 7, 9, 12, 17}

    def _stub_cb(df_hist, timeframe, symbol, **kwargs):
        cur_idx = len(df_hist) - 1
        if cur_idx not in fire_bars:
            return Analysis(symbol, timeframe, 100.0, "bullish", signals=[])
        sig = Signal(
            symbol=symbol,
            timeframe=timeframe,
            engine="RANGE",
            side="long",
            entry=100.0,
            sl=95.0,
            tp1=None,
            tp2=111.0,
            net_rr=2.0,
            grade="S",
            score=90,
            mode="BOX_DEVIATION",
            tp_mode="SINGLE_TP",
            quality_multiplier=1.0,
        )
        return Analysis(symbol, timeframe, 100.0, "bullish", signals=[sig])

    monkeypatch.setattr(bt.core_analysis, "analyze", _stub_cb)
    cfg = BacktestConfig(
        initial_capital=1000.0,
        warmup_bars=5,
        daily_loss_limit_pct=10.0,  # Tách riêng để kiểm chuẩn nhánh 3 lệnh thua liên tiếp <= -0.3R
        loss_streak_limit=3,
    )
    rep = run_portfolio_backtest(
        pair_dfs,
        "4h",
        pair_risk_cfg={"BTC/USDT": {"risk_pct": 1.0, "max_alloc_pct": 25.0}},
        config=cfg,
    )

    # Bar 12 bị chặn bởi Circuit Breaker, Bar 17 mở lại và thắng TP
    assert rep.blocked_counts.get("circuit_breaker", 0) >= 1
    assert rep.total_trades == 4
    assert [t.exit_reason for t in rep.trades] == ["SL", "SL", "SL", "TP"]
    assert all(t.net_pnl_r <= -0.3 for t in rep.trades[:3])
    assert rep.trades[3].net_pnl_usdt > 0.0


def test_signal_filters_and_trade_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    sig_counter_box_dev = Signal(
        symbol="BTC/USDT",
        timeframe="4h",
        engine="RANGE",
        side="long",
        entry=100.0,
        sl=95.0,
        tp1=105.0,
        tp2=110.0,
        net_rr=2.5,
        grade="S",
        score=95,
        mode="BOX_DEVIATION",
        tp_mode="SINGLE_TP",
        quality_multiplier=1.0,
        is_counter_trend=True,
    )
    sig_box_limit = Signal(
        symbol="BTC/USDT",
        timeframe="4h",
        engine="RANGE",
        side="long",
        entry=100.0,
        sl=95.0,
        tp1=105.0,
        tp2=110.0,
        net_rr=2.2,
        grade="A",
        score=85,
        mode="BOX_LIMIT",
        tp_mode="SINGLE_TP",
        quality_multiplier=1.0,
        is_counter_trend=False,
    )
    sig_sd_trend = Signal(
        symbol="BTC/USDT",
        timeframe="4h",
        engine="SD",
        side="long",
        entry=100.0,
        sl=95.0,
        tp1=105.0,
        tp2=110.0,
        net_rr=2.1,
        grade="A",
        score=80,
        mode="ZONE",
        tp_mode="SINGLE_TP",
        quality_multiplier=1.0,
        is_counter_trend=False,
    )
    all_sigs = [sig_counter_box_dev, sig_box_limit, sig_sd_trend]

    # Mặc định: ưu tiên BOX_DEVIATION
    assert bt._select_best_signal(all_sigs, 1.8, BacktestConfig()) is sig_counter_box_dev
    # Tắt counter_trend -> loại BOX_DEVIATION ngược xu hướng, chọn SD hạng A (ưu tiên hơn BOX_LIMIT)
    assert bt._select_best_signal(all_sigs, 1.8, BacktestConfig(allow_counter_trend=False)) is sig_sd_trend
    # Chỉ có BOX_LIMIT + tắt allow_box_limit -> None
    assert bt._select_best_signal([sig_box_limit], 1.8, BacktestConfig(allow_box_limit=False)) is None
    # Chỉ cho phép engine SD -> chọn sig_sd_trend
    assert bt._select_best_signal(all_sigs, 1.8, BacktestConfig(allowed_engines=("SD",))) is sig_sd_trend
    # Chỉ cho phép engine RANGE + tắt counter_trend + tắt box_limit -> None
    assert (
        bt._select_best_signal(
            all_sigs,
            1.8,
            BacktestConfig(
                allowed_engines=("RANGE",),
                allow_counter_trend=False,
                allow_box_limit=False,
            ),
        )
        is None
    )

    # Kiểm chứng metadata is_counter_trend & grade truyền từ Signal -> BacktestTrade
    bars = [(100.0, 101.0, 99.0, 100.0) for _ in range(12)]
    bars[8] = (100.0, 112.0, 99.5, 111.0)
    df = _make_ohlcv(bars, freq="4h")

    def _stub_meta(df_hist, timeframe, symbol, **kwargs):
        if len(df_hist) != 6:
            return Analysis(symbol, timeframe, 100.0, "bearish", signals=[])
        return Analysis(symbol, timeframe, 100.0, "bearish", signals=[sig_counter_box_dev])

    monkeypatch.setattr(bt.core_analysis, "analyze", _stub_meta)
    rep_allow = run_single_pair_backtest(
        df,
        "BTC/USDT",
        "4h",
        config=BacktestConfig(warmup_bars=5, allow_counter_trend=True),
    )
    assert rep_allow.total_trades == 1
    assert rep_allow.trades[0].is_counter_trend is True
    assert rep_allow.trades[0].grade == "S"

    rep_block = run_single_pair_backtest(
        df,
        "BTC/USDT",
        "4h",
        config=BacktestConfig(warmup_bars=5, allow_counter_trend=False),
    )
    assert rep_block.total_trades == 0


def test_htf_trend_passed_no_lookahead_and_window_bars(monkeypatch: pytest.MonkeyPatch) -> None:
    # 12 nến 4h (2 ngày: 2026-01-01 và 2026-01-02)
    bars_4h = [(100.0, 101.0, 99.0, 100.0) for _ in range(12)]
    df_4h = _make_ohlcv(bars_4h, start="2026-01-01 00:00:00+00:00", freq="4h")

    # 3 nến 1d: 2026-01-01, 2026-01-02, 2026-01-03
    htf_df = _make_ohlcv(
        [(100.0, 102.0, 98.0, 101.0)] * 3,
        start="2026-01-01 00:00:00+00:00",
        freq="1d",
    )
    fake_trend = pd.Series(
        ["sideway", "bullish", "bearish"],
        index=htf_df.index,
        dtype=object,
    )
    monkeypatch.setattr(bt.sd, "htf_trend_series", lambda _df: fake_trend)

    seen_single: List[tuple[pd.Timestamp, object, int]] = []

    def _spy_analyze(df_hist, timeframe, symbol, **kwargs):
        seen_single.append((df_hist.index[-1], kwargs.get("htf_trend"), len(df_hist)))
        return Analysis(symbol, timeframe, 100.0, "sideway", signals=[])

    monkeypatch.setattr(bt.core_analysis, "analyze", _spy_analyze)
    cfg = BacktestConfig(warmup_bars=2, window_bars=4)
    run_single_pair_backtest(df_4h, "BTC/USDT", "4h", htf_df=htf_df, config=cfg)

    assert len(seen_single) == 10
    for ts, htf_tr, hist_len in seen_single:
        # Cửa sổ trượt không vượt quá window_bars=4
        assert hist_len <= 4
        # Ngày 2026-01-01 chỉ thấy trend của 2026-01-01 ("sideway"), KHÔNG lookahead sang 2026-01-02 ("bullish")
        if ts < pd.Timestamp("2026-01-02 00:00:00+00:00"):
            assert htf_tr == "sideway"
        else:
            assert htf_tr == "bullish"

    # Kiểm chứng tương tự cho run_portfolio_backtest
    seen_port: List[tuple[pd.Timestamp, object, int]] = []

    def _spy_analyze_port(df_hist, timeframe, symbol, **kwargs):
        seen_port.append((df_hist.index[-1], kwargs.get("htf_trend"), len(df_hist)))
        return Analysis(symbol, timeframe, 100.0, "sideway", signals=[])

    monkeypatch.setattr(bt.core_analysis, "analyze", _spy_analyze_port)
    run_portfolio_backtest(
        {"BTC/USDT": df_4h},
        "4h",
        htf_dfs={"BTC/USDT": htf_df},
        config=cfg,
    )
    assert len(seen_port) == 10
    for ts, htf_tr, hist_len in seen_port:
        assert hist_len <= 4
        expected = "sideway" if ts < pd.Timestamp("2026-01-02 00:00:00+00:00") else "bullish"
        assert htf_tr == expected
