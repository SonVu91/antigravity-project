"""Bộ chuyển mạch Chu kỳ Vĩ mô 2 Mùa (Macro Regime Switch — thuần toán học, không I/O).

Quy tắc định lượng đã kiểm định 8 năm (2019–2026, 2 chu kỳ 4 năm):
- Mùa BULL: BTC 1D đóng cửa > EMA200 liên tiếp `confirm_days` (3 ngày) -> 60% Trend Core Spot + 40% S&D.
- Mùa BEAR: BTC 1D đóng cửa < EMA200 liên tiếp `confirm_days` (3 ngày) -> 0% Trend Core (USDT) + 80% S&D.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from . import indicators as ind

DEFAULT_EMA_PERIOD = 200
DEFAULT_CONFIRM_DAYS = 3
DEFAULT_TREND_COINS: Tuple[str, ...] = ("BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT")


@dataclass
class MacroRegimeStatus:
    regime: str                           # "BULL" | "BEAR"
    anchor_symbol: str
    last_close: float
    ema200: float
    dist_pct: float                       # (close - ema200) / ema200 * 100
    pending_days: int                     # số ngày ngược chiều đang tích lũy (0 .. confirm_days-1)
    confirm_days: int
    switched_today: bool                  # True nếu nến đóng cuối vừa chuyển mùa
    trend_alloc_pct: float                # 60.0 khi BULL, 0.0 khi BEAR
    sd_alloc_pct: float                   # 40.0 khi BULL, 80.0 khi BEAR
    trend_core_coins: Tuple[str, ...]
    as_of: Optional[object] = None


def compute_regime_series(
    df_1d: pd.DataFrame,
    ema_period: int = DEFAULT_EMA_PERIOD,
    confirm_days: int = DEFAULT_CONFIRM_DAYS,
) -> Tuple[pd.Series, int]:
    """Trả về (chuỗi boolean True=BULL / False=BEAR trên nến đã đóng, số ngày pending hiện tại).

    Lưu ý: chuỗi trả về ứng với trạng thái đã xác nhận tại thời điểm đóng mỗi nến 1D
    (không nhìn trước tương lai; khi dùng cho backtest đa ngày thì shift(1)).
    """
    close = df_1d["close"].astype(float)
    e = ind.ema(close, ema_period)
    above = (close > e).to_numpy()
    e_vals = e.to_numpy()

    out = np.zeros(len(close), dtype=bool)
    state = False
    streak = 0
    cd = max(1, int(confirm_days))

    for i in range(len(close)):
        if np.isnan(e_vals[i]):
            out[i] = False
            streak = 0
            continue
        if bool(above[i]) != state:
            streak += 1
            if streak >= cd:
                state = bool(above[i])
                streak = 0
        else:
            streak = 0
        out[i] = state

    return pd.Series(out, index=close.index, dtype=bool), streak


def evaluate_macro_regime(
    df_1d: pd.DataFrame,
    cfg: Optional[Dict] = None,
) -> MacroRegimeStatus:
    """Đánh giá trạng thái Chu kỳ Vĩ mô hiện tại từ DataFrame nến 1D đã đóng."""
    c = cfg or {}
    anchor = str(c.get("anchor_symbol", "BTC/USDT"))
    ema_period = int(c.get("ema_period", DEFAULT_EMA_PERIOD))
    confirm_days = int(c.get("confirm_days", DEFAULT_CONFIRM_DAYS))
    bull_trend = float(c.get("bull_trend_alloc_pct", 60.0))
    bull_sd = float(c.get("bull_sd_alloc_pct", 40.0))
    bear_trend = float(c.get("bear_trend_alloc_pct", 0.0))
    bear_sd = float(c.get("bear_sd_alloc_pct", 80.0))
    raw_coins = c.get("trend_core_coins")
    trend_coins = tuple(str(s) for s in raw_coins) if raw_coins else DEFAULT_TREND_COINS

    if df_1d is None or df_1d.empty:
        return MacroRegimeStatus(
            regime="BEAR",
            anchor_symbol=anchor,
            last_close=0.0,
            ema200=0.0,
            dist_pct=0.0,
            pending_days=0,
            confirm_days=confirm_days,
            switched_today=False,
            trend_alloc_pct=bear_trend,
            sd_alloc_pct=bear_sd,
            trend_core_coins=trend_coins,
            as_of=None,
        )

    close = df_1d["close"].astype(float)
    e = ind.ema(close, ema_period)
    reg_ser, pending = compute_regime_series(df_1d, ema_period=ema_period, confirm_days=confirm_days)

    is_bull = bool(reg_ser.iloc[-1])
    switched = bool(len(reg_ser) >= 2 and bool(reg_ser.iloc[-1]) != bool(reg_ser.iloc[-2]))
    last_c = float(close.iloc[-1])
    last_e = float(e.iloc[-1]) if not np.isnan(e.iloc[-1]) else last_c
    dist_pct = ((last_c - last_e) / last_e * 100.0) if last_e > 0 else 0.0

    return MacroRegimeStatus(
        regime="BULL" if is_bull else "BEAR",
        anchor_symbol=anchor,
        last_close=last_c,
        ema200=last_e,
        dist_pct=dist_pct,
        pending_days=pending,
        confirm_days=confirm_days,
        switched_today=switched,
        trend_alloc_pct=bull_trend if is_bull else bear_trend,
        sd_alloc_pct=bull_sd if is_bull else bear_sd,
        trend_core_coins=trend_coins,
        as_of=df_1d.index[-1],
    )


def build_trend_core_plan(
    status: MacroRegimeStatus,
    total_capital_usdt: float,
) -> List[Tuple[str, float]]:
    """Trả về danh sách (symbol, target_usdt) cho ngăn Trend Core Spot (0.0 khi BEAR)."""
    cap = max(0.0, float(total_capital_usdt))
    if status.regime != "BULL" or status.trend_alloc_pct <= 0.0 or not status.trend_core_coins:
        return [(sym, 0.0) for sym in status.trend_core_coins]
    sleeve = cap * (status.trend_alloc_pct / 100.0)
    per_coin = sleeve / len(status.trend_core_coins)
    return [(sym, round(per_coin, 2)) for sym in status.trend_core_coins]
