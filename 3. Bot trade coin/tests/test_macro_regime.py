"""Unit test cho Macro Regime Switch (Kiến trúc 2 Mùa: BULL Trend Core 60% / BEAR USDT + S&D)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from src.core.macro_regime import (
    MacroRegimeStatus,
    build_trend_core_plan,
    compute_regime_series,
    evaluate_macro_regime,
)
from src.telegram_ui import formatters as fm


def _make_1d_df(closes: list[float]) -> pd.DataFrame:
    idx = pd.date_range("2025-01-01", periods=len(closes), freq="1D", tz="UTC")
    arr = np.array(closes, dtype=float)
    return pd.DataFrame(
        {"open": arr, "high": arr * 1.01, "low": arr * 0.99, "close": arr, "volume": 1000.0},
        index=idx,
    )


def test_hysteresis_requires_3_consecutive_days_and_ignores_whipsaw():
    # 20 ngày đi ngang ở 100 -> EMA10 = 100, đang ở BEAR (state khởi đầu False)
    # 2 ngày vọt lên 120 (chưa đủ 3 ngày) -> vẫn BEAR, pending_days=2
    closes = [100.0] * 20 + [120.0, 120.0]
    df = _make_1d_df(closes)
    ser, pending = compute_regime_series(df, ema_period=10, confirm_days=3)
    assert bool(ser.iloc[-1]) is False
    assert pending == 2

    # Thêm ngày thứ 3 đóng 120 -> chính thức chuyển sang BULL, switched_today=True, pending=0
    df3 = _make_1d_df(closes + [120.0])
    st = evaluate_macro_regime(df3, {"ema_period": 10, "confirm_days": 3})
    assert st.regime == "BULL"
    assert st.switched_today is True
    assert st.pending_days == 0
    assert st.trend_alloc_pct == pytest.approx(60.0)
    assert st.sd_alloc_pct == pytest.approx(40.0)

    # Nhúng 1 ngày xuống 80 -> chưa gãy BULL (chống whipsaw), pending_days=1
    df_dip = _make_1d_df(closes + [120.0, 80.0])
    st_dip = evaluate_macro_regime(df_dip, {"ema_period": 10, "confirm_days": 3})
    assert st_dip.regime == "BULL"
    assert st_dip.switched_today is False
    assert st_dip.pending_days == 1

    # 3 ngày liên tiếp xuống 80 -> chính thức chuyển sang BEAR, Trend Core = 0%, S&D = 80%
    df_bear = _make_1d_df(closes + [120.0, 80.0, 80.0, 80.0])
    st_bear = evaluate_macro_regime(df_bear, {"ema_period": 10, "confirm_days": 3})
    assert st_bear.regime == "BEAR"
    assert st_bear.switched_today is True
    assert st_bear.trend_alloc_pct == pytest.approx(0.0)
    assert st_bear.sd_alloc_pct == pytest.approx(80.0)


def test_build_trend_core_plan_bull_vs_bear():
    st_bull = MacroRegimeStatus(
        regime="BULL", anchor_symbol="BTC/USDT", last_close=90000.0, ema200=70000.0,
        dist_pct=28.57, pending_days=0, confirm_days=3, switched_today=True,
        trend_alloc_pct=60.0, sd_alloc_pct=40.0,
        trend_core_coins=("BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT"),
    )
    plan_bull = build_trend_core_plan(st_bull, 1000.0)
    assert plan_bull == [
        ("BTC/USDT", 150.0),
        ("ETH/USDT", 150.0),
        ("BNB/USDT", 150.0),
        ("SOL/USDT", 150.0),
    ]

    st_bear = MacroRegimeStatus(
        regime="BEAR", anchor_symbol="BTC/USDT", last_close=47000.0, ema200=68000.0,
        dist_pct=-30.88, pending_days=0, confirm_days=3, switched_today=False,
        trend_alloc_pct=0.0, sd_alloc_pct=80.0,
        trend_core_coins=("BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT"),
    )
    plan_bear = build_trend_core_plan(st_bear, 1000.0)
    assert all(amt == 0.0 for _, amt in plan_bear)


def test_pairs_yaml_macro_regime_and_formatters():
    cfg_path = Path(__file__).resolve().parents[1] / "config" / "pairs.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    mr = cfg["macro_regime"]
    assert mr["enabled"] is True
    assert mr["anchor_symbol"] == "BTC/USDT"
    assert mr["ema_period"] == 200
    assert mr["confirm_days"] == 3
    assert mr["bull_trend_alloc_pct"] == pytest.approx(60.0)
    assert mr["bear_sd_alloc_pct"] == pytest.approx(80.0)

    st = MacroRegimeStatus(
        regime="BEAR", anchor_symbol="BTC/USDT", last_close=47381.0, ema200=68200.0,
        dist_pct=-30.5, pending_days=0, confirm_days=3, switched_today=False,
        trend_alloc_pct=0.0, sd_alloc_pct=80.0,
        trend_core_coins=("BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT"),
    )
    line = fm.macro_regime_line(st)
    assert "BEAR" in line and "Trend Core 0% (USDT)" in line
    assert "&lt; EMA200" in line and "< EMA200" not in line
    rep = fm.macro_regime_report(st, capital_usdt=1000.0, is_switch_alert=True)
    assert "CẢNH BÁO CHUYỂN MÙA VĨ MÔ" in rep
    assert "&lt; EMA200" in rep and "< EMA200" not in rep
    rad = fm.radar_text("🎯 Radar định kỳ", [], run_mode="PAPER", min_rr=2.5, regime_line=line)
    assert "Chu kỳ vĩ mô" in rad

    st_bull = MacroRegimeStatus(
        regime="BULL", anchor_symbol="BTC/USDT", last_close=92000.0, ema200=70000.0,
        dist_pct=31.4, pending_days=0, confirm_days=3, switched_today=False,
        trend_alloc_pct=60.0, sd_alloc_pct=40.0,
        trend_core_coins=("BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT"),
    )
    line_bull = fm.macro_regime_line(st_bull)
    assert "&gt; EMA200" in line_bull and "> EMA200" not in line_bull
    rep_bull = fm.macro_regime_report(st_bull, capital_usdt=1000.0)
    assert "&gt; EMA200" in rep_bull and "> EMA200" not in rep_bull
