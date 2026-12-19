"""Tổng hợp phân tích 1 khung (S&D + Range Box + tín hiệu). Thuần toán học, không I/O."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import pandas as pd

from . import range_engine as rng
from . import sd_engine as sd
from .models import RangeBox, Signal, Zone

MAX_DISPLAY_ZONES = 6
RADAR_DIST_PCT = {"15m": (1.0, 4.0), "1h": (1.0, 4.0)}   # 4h/1d: (1.5, proximal_max_pct theo cặp)
DEFAULT_RADAR_RANGE = (1.5, 10.0)
SWING_LOOKBACK = 100


@dataclass
class Analysis:
    symbol: str
    timeframe: str
    last_close: float
    trend: str
    zones: List[Zone] = field(default_factory=list)       # đã sắp theo điểm giảm dần
    box: Optional[RangeBox] = None
    signals: List[Signal] = field(default_factory=list)   # S&D (S/A) + Range Box
    last_ts: Optional[object] = None

    @property
    def top_zones(self) -> List[Zone]:
        return self.zones[:MAX_DISPLAY_ZONES]

    def strong_zones(self, n: int = 3) -> List[Zone]:
        return [z for z in self.zones if z.grade in ("S", "A")][:n]


def zone_distance_pct(zone: Zone, last_close: float) -> float:
    """Khoảng cách (%) từ giá hiện tại tới Proximal; dương = vùng nằm đúng phía (demand dưới, supply trên)."""
    if last_close <= 0:
        return float("nan")
    d = (last_close - zone.proximal) if zone.kind == "demand" else (zone.proximal - last_close)
    return d / last_close * 100.0


def _tp2_for(zone: Zone, zones: List[Zone], df: pd.DataFrame) -> Optional[float]:
    """TP2: vùng cản S/A gần nhất ở chiều đối diện; fallback đỉnh/đáy swing gần đây."""
    entry = zone.proximal
    if zone.kind == "demand":
        opp = [z.proximal for z in zones if z.kind == "supply" and z.grade in ("S", "A") and z.proximal > entry]
        if opp:
            return min(opp)
        hi = float(df["high"].iloc[-SWING_LOOKBACK:].max())
        return hi if hi > entry else None
    opp = [z.proximal for z in zones if z.kind == "demand" and z.grade in ("S", "A") and z.proximal < entry]
    if opp:
        return max(opp)
    lo = float(df["low"].iloc[-SWING_LOOKBACK:].min())
    return lo if lo < entry else None


def analyze(df: pd.DataFrame, timeframe: str, symbol: str,
            htf_zones: Optional[List[Zone]] = None, sl_buffer_atr: float = sd.DEFAULT_SL_BUFFER_ATR,
            with_range: Optional[bool] = None) -> Analysis:
    coin = symbol.split("/")[0]
    last = float(df["close"].iloc[-1])
    ts = df.index[-1] if len(df) else None
    try:
        trend = str(sd.htf_trend_series(df).iloc[-1])
    except Exception:  # noqa: BLE001 - dữ liệu quá ngắn
        trend = "sideway"
    zones = sd.build_zones(df, timeframe, htf_zones) if len(df) >= 20 else []
    zones = sorted(zones, key=lambda z: (z.score, z.formed_idx), reverse=True)
    an = Analysis(symbol, timeframe, last, trend, zones, last_ts=ts)

    for z in zones:
        if z.grade not in ("S", "A") or zone_distance_pct(z, last) <= 0:
            continue
        tp2 = _tp2_for(z, zones, df)
        if tp2 is None:
            continue
        sig = sd.build_signal(z, symbol, tp2, sl_buffer_atr=sl_buffer_atr, b_zones=zones)
        sig.note = f"dist={zone_distance_pct(z, last):.1f}%"
        an.signals.append(sig)

    if with_range is None:
        with_range = timeframe in rng.CYCLE_CAP
    if with_range and len(df) >= rng.MIN_LEN + 12:
        box = rng.find_range_box(df, timeframe, coin)
        if box is not None:
            box = rng.update_box(box, df)
            an.box = box
            if rng.cycle_allowed(box):
                for side in ("long", "short"):
                    s = rng.box_limit_signal(box, symbol, side)
                    if s is not None:
                        an.signals.append(s)
    return an


def radar_signals(an: Analysis, proximal_max_pct: Optional[float] = None) -> List[Signal]:
    """Bộ lọc Radar: S/A, Net R:R >= 1.8, Proximal cách giá trong [1.5%, max] (1h: 1–4%);
    Range Box: đã qua bộ lọc % lãi + Net R:R trong range_engine."""
    lo, hi = RADAR_DIST_PCT.get(an.timeframe, (DEFAULT_RADAR_RANGE[0], proximal_max_pct or DEFAULT_RADAR_RANGE[1]))
    out: List[Signal] = []
    for s in an.signals:
        if s.engine == "RANGE":
            out.append(s)
            continue
        if not sd.passes_radar_filter(s):
            continue
        dist = abs(s.entry - an.last_close) / an.last_close * 100.0
        if lo <= dist <= hi:
            out.append(s)
    return out
