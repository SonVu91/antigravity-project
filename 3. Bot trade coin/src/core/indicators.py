"""Chỉ báo thuần pandas/numpy (không I/O). Chuẩn TradingView: Wilder's RMA."""
from __future__ import annotations

import numpy as np
import pandas as pd

# (L, R) pivot theo khung thời gian
PIVOT_PARAMS = {
    "15m": (5, 5),
    "1h": (5, 5),
    "4h": (3, 3),
    "1d": (3, 3),
    "1w": (3, 3),
}
RANGE_PIVOT_PARAMS = (2, 2)


def rma(series: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RMA: ewm(alpha=1/period, adjust=False)."""
    return series.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def sma(series: pd.Series, window: int = 20) -> pd.Series:
    return series.rolling(window).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()],
        axis=1,
    ).max(axis=1, skipna=True)
    return tr


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    return rma(true_range(df), period)


def adx(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """Trả về DataFrame gồm plus_di, minus_di, adx (Wilder)."""
    up = df["high"].diff()
    down = -df["low"].diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    plus_dm.iloc[0] = 0.0
    minus_dm.iloc[0] = 0.0
    atr_ = rma(true_range(df), period)
    plus_di = 100.0 * rma(plus_dm, period) / atr_
    minus_di = 100.0 * rma(minus_dm, period) / atr_
    denom = (plus_di + minus_di).replace(0.0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / denom
    adx_ = dx.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    return pd.DataFrame({"plus_di": plus_di, "minus_di": minus_di, "adx": adx_})


def pivots(df: pd.DataFrame, left: int, right: int) -> pd.DataFrame:
    """Pivot non-repainting.

    Giá trị đặt tại nến pivot i, nhưng chỉ xác nhận khi nến i+right đóng; do đó
    `right` nến cuối luôn NaN và thêm dữ liệu tương lai không đổi kết quả cũ.
    Pivot High: high[i] > left nến trước và >= right nến sau.
    Pivot Low : low[i] < left nến trước và <= right nến sau.
    """
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    n = len(df)
    ph = np.full(n, np.nan)
    pl = np.full(n, np.nan)
    for i in range(left, n - right):
        h, l_ = high[i], low[i]
        if h > high[i - left:i].max() and h >= high[i + 1:i + right + 1].max():
            ph[i] = h
        if l_ < low[i - left:i].min() and l_ <= low[i + 1:i + right + 1].min():
            pl[i] = l_
    return pd.DataFrame({"pivot_high": ph, "pivot_low": pl}, index=df.index)


def confirmed_pivots(df: pd.DataFrame, left: int, right: int) -> pd.DataFrame:
    """Pivot gần nhất ĐÃ xác nhận tại mỗi nến t (dịch `right` nến + ffill)."""
    p = pivots(df, left, right)
    return p.shift(right).ffill()


def pivots_for_timeframe(df: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    left, right = PIVOT_PARAMS[timeframe]
    return pivots(df, left, right)
