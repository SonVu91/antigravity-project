"""Engine 2: Range Box sau biến động (thuần toán học, không I/O)."""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from . import indicators as ind
from .models import RangeBox, Signal
from .sd_engine import MIN_NET_RR, net_rr

MIN_LEN, MAX_LEN = 8, 40
PRE_WINDOW = (10, 25)
PRE_ATR_MULT = 4.0
PRE_PCT = {"4h": 10.0, "1d": 18.0}
FLAT_PIVOT_ATR = 1.0
FLAT_EMA_ATR = 1.5
BODY_INSIDE_RATIO = 0.8
BREAK_ATR = 0.5
CYCLE_CAP = {"4h": 3, "1d": 2}
MIN_EXPECTED_PROFIT_PCT = {"4h": 5.0, "1d": 10.0}
MIN_BOX_WIDTH_PCT = {
    "BTC": {"4h": 4.5, "1d": 9.0},
    "ADA": {"4h": 7.0, "1d": 14.0},
    "NIGHT": {"4h": 10.0, "1d": 20.0},
}
LOWER_TF = {"4h": "1h", "1d": "4h"}
LIMIT_OFFSET = 0.12
LIMIT_SL_ATR = 0.6
DEV_SL_ATR = 0.2
DEV_TP_FRAC = 0.85


def min_box_width(coin: str, timeframe: str) -> float:
    return MIN_BOX_WIDTH_PCT.get(coin.upper(), MIN_BOX_WIDTH_PCT["BTC"])[timeframe]


def pre_impulse_ok(df: pd.DataFrame, start: int, atr_: np.ndarray, timeframe: str) -> bool:
    """Trong 10–25 nến trước hộp có nhịp >= 4 ATR (đầu sóng) hoặc >= 10% (4h) / 18% (1d)."""
    lo_n = start - PRE_WINDOW[1]
    s0 = max(0, lo_n)
    if start - s0 < PRE_WINDOW[0]:
        return False
    seg = df.iloc[s0:start]
    move = float(seg["high"].max() - seg["low"].min())
    ref = atr_[s0]
    if np.isnan(ref):
        ref = atr_[start - 1]
    pct = move / float(seg["low"].min()) * 100.0
    return (not np.isnan(ref) and move >= PRE_ATR_MULT * ref) or pct >= PRE_PCT[timeframe]


def find_range_box(df: pd.DataFrame, timeframe: str, coin: str = "BTC",
                   min_len: int = MIN_LEN, max_len: int = MAX_LEN) -> Optional[RangeBox]:
    """Tìm hộp kết thúc ở nến đã đóng cuối cùng (ưu tiên cửa sổ dài nhất), Freeze High/Low."""
    n = len(df)
    end = n - 1
    atr_s = ind.atr(df)
    atr_ = atr_s.to_numpy()
    a = atr_[end]
    if n < min_len + 12 or np.isnan(a) or a <= 0:
        return None
    ema20 = ind.ema(df["close"], 20).to_numpy()
    pv = ind.pivots(df, *ind.RANGE_PIVOT_PARAMS)
    ph_all, pl_all = pv["pivot_high"].to_numpy(), pv["pivot_low"].to_numpy()
    body_top = np.maximum(df["open"].to_numpy(), df["close"].to_numpy())
    body_bot = np.minimum(df["open"].to_numpy(), df["close"].to_numpy())

    for length in range(max_len, min_len - 1, -1):
        start = end - length + 1
        if start < 0:
            continue
        phs = ph_all[start:end + 1]
        pls = pl_all[start:end + 1]
        phs, pls = phs[~np.isnan(phs)], pls[~np.isnan(pls)]
        if len(phs) < 2 or len(pls) < 2:
            continue
        if np.ptp(phs) > FLAT_PIVOT_ATR * a or np.ptp(pls) > FLAT_PIVOT_ATR * a:
            continue
        if abs(ema20[end] - ema20[start]) > FLAT_EMA_ATR * a:
            continue
        high, low = float(phs.max()), float(pls.min())
        if high <= low:
            continue
        inside = (body_top[start:end + 1] <= high) & (body_bot[start:end + 1] >= low)
        if inside.mean() < BODY_INSIDE_RATIO:
            continue
        width_pct = (high - low) / low * 100.0
        if width_pct < min_box_width(coin, timeframe):
            continue
        if not pre_impulse_ok(df, start, atr_, timeframe):
            continue
        ts = df.index[end] if isinstance(df.index, pd.DatetimeIndex) else None
        return RangeBox(timeframe, high, low, start, end, float(a), float(width_pct), end_ts=ts)
    return None


def range_regime_ok(df: pd.DataFrame) -> bool:
    """Regime Switch: Range Box kích hoạt khi ADX_14 < 20 hoặc ADX dốc xuống từ > 30."""
    adx_s = ind.adx(df)["adx"].dropna()
    if len(adx_s) < 2:
        return False
    return bool(
        adx_s.iloc[-1] < 20.0
        or (adx_s.iloc[-6:-1].max() > 30.0 and adx_s.iloc[-1] < adx_s.iloc[-2])
    )


def find_active_range_box(df: pd.DataFrame, timeframe: str, coin: str = "BTC",
                          min_len: int = MIN_LEN, max_len: int = MAX_LEN,
                          lookback_end: int = 20) -> Optional[RangeBox]:
    """Tìm hộp hợp lệ sớm nhất trong cửa sổ lookback_end nến gần nhất rồi update_box trên toàn bộ df
    để giữ Freeze High/Low và đếm đúng số vòng (cycles) thực tế."""
    n = len(df)
    start_end = max(min_len + 12, n - 1 - lookback_end)
    for end_idx in range(start_end, n):
        box = find_range_box(df.iloc[:end_idx + 1], timeframe, coin, min_len=min_len, max_len=max_len)
        if box is None:
            continue
        box = update_box(box, df)
        if box.status == "ACTIVE":
            return box
    return None


def update_box(box: RangeBox, df: pd.DataFrame) -> RangeBox:
    """Cập nhật BROKEN (close vượt biên > 0.5 ATR) và đếm số vòng (chạm biên này → biên kia)."""
    close = df["close"].to_numpy()
    hi_, lo_ = df["high"].to_numpy(), df["low"].to_numpy()
    edge = LIMIT_OFFSET * box.height
    last, cycles = None, 0
    for t in range(box.end_idx + 1, len(df)):
        if close[t] > box.high + BREAK_ATR * box.atr or close[t] < box.low - BREAK_ATR * box.atr:
            box.status = "BROKEN"
            break
        side = "top" if hi_[t] >= box.high - edge else "bot" if lo_[t] <= box.low + edge else None
        if side is not None:
            if last is not None and side != last:
                cycles += 1
            last = side
    box.cycles = cycles
    return box


def cycle_allowed(box: RangeBox) -> bool:
    return box.status == "ACTIVE" and box.cycles < CYCLE_CAP.get(box.timeframe, 2)


def _range_quality_multiplier(cycles: int, cap: int, mode: str, is_counter_trend: bool) -> float:
    if is_counter_trend or (cycles + 1) >= cap:
        return 0.5
    if mode == "BOX_LIMIT":
        return 0.75
    if mode == "BOX_DEVIATION":
        return 1.0 if cycles < 2 else 0.5
    return 0.5


def _make_signal(box: RangeBox, symbol: str, side: str, entry: float, sl: float, tp: float,
                 mode: str, htf_trend: str = "sideway", **fees) -> Optional[Signal]:
    profit_pct = abs(tp - entry) / entry * 100.0
    rr = net_rr(entry, sl, tp, **fees)
    if profit_pct < MIN_EXPECTED_PROFIT_PCT.get(box.timeframe, 5.0) or rr < MIN_NET_RR:
        return None
    cap = CYCLE_CAP.get(box.timeframe, 2)
    is_counter = (side == "long" and htf_trend == "bearish") or (side == "short" and htf_trend == "bullish")
    return Signal(symbol=symbol, timeframe=box.timeframe, engine="RANGE", side=side, entry=entry,
                  sl=sl, tp1=None, tp2=tp, net_rr=rr, blended_rr=rr, tp2_rr=rr,
                  grade_label=f"Box Vòng {min(box.cycles + 1, cap)}/{cap}",
                  mode=mode, tp_mode="SINGLE_TP",
                  quality_multiplier=_range_quality_multiplier(box.cycles, cap, mode, is_counter),
                  is_counter_trend=is_counter, expected_profit_pct=profit_pct)


def box_limit_signal(box: RangeBox, symbol: str, side: str, htf_trend: str = "sideway", **fees) -> Optional[Signal]:
    """BOX_LIMIT: Entry/TP cách biên 12% chiều cao hộp, SL ngoài biên 0.6 ATR."""
    h, off = box.height, LIMIT_OFFSET * box.height
    if side == "long":
        entry, tp, sl = box.low + off, box.high - off, box.low - LIMIT_SL_ATR * box.atr
    else:
        entry, tp, sl = box.high - off, box.low + off, box.high + LIMIT_SL_ATR * box.atr
    return _make_signal(box, symbol, side, entry, sl, tp, "BOX_LIMIT", htf_trend=htf_trend, **fees)


def box_deviation_signal(box: RangeBox, ltf_df: pd.DataFrame, symbol: str,
                         htf_trend: str = "sideway", **fees) -> Optional[Signal]:
    """BOX_DEVIATION: nến khung nhỏ hơn 1 bậc quét râu ngoài biên rồi ĐÓNG cửa quay vào hộp.
    SL = ngoài râu + 0.2 ATR; TP = 85% quãng tới cạnh đối diện."""
    last = ltf_df.iloc[-1]
    if last["low"] < box.low and last["close"] > box.low:
        entry = float(last["close"])
        sl = float(last["low"]) - DEV_SL_ATR * box.atr
        tp = box.low + DEV_TP_FRAC * box.height
        return _make_signal(box, symbol, "long", entry, sl, tp, "BOX_DEVIATION", htf_trend=htf_trend, **fees)
    if last["high"] > box.high and last["close"] < box.high:
        entry = float(last["close"])
        sl = float(last["high"]) + DEV_SL_ATR * box.atr
        tp = box.high - DEV_TP_FRAC * box.height
        return _make_signal(box, symbol, "short", entry, sl, tp, "BOX_DEVIATION", htf_trend=htf_trend, **fees)
    return None
