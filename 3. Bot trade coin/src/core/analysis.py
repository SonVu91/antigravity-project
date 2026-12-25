"""Tổng hợp phân tích 1 khung (S&D + Range Box + tín hiệu). Thuần toán học, không I/O."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import pandas as pd

from . import indicators as ind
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
    ratio_metrics: Optional[dict] = None

    @property
    def top_zones(self) -> List[Zone]:
        return self.zones[:MAX_DISPLAY_ZONES]

    def strong_zones(self, n: int = 3) -> List[Zone]:
        return [z for z in self.zones if z.grade in ("S", "A")][:n]


def zone_distance_pct(zone: Zone, last_close: float) -> float:
    """Khoảng cách (%) có dấu từ giá hiện tại tới Proximal: âm = nằm DƯỚI giá, dương = nằm TRÊN giá."""
    if last_close <= 0:
        return float("nan")
    return (zone.proximal - last_close) / last_close * 100.0


def _is_valid_side(zone: Zone, last_close: float) -> bool:
    return (zone.kind == "demand" and zone.proximal < last_close) or (
        zone.kind == "supply" and zone.proximal > last_close
    )


def analyze(df: pd.DataFrame, timeframe: str, symbol: str,
            htf_zones: Optional[List[Zone]] = None, sl_buffer_atr: float = sd.DEFAULT_SL_BUFFER_ATR,
            with_range: Optional[bool] = None, htf_trend: Optional[str] = None,
            is_cross: bool = False, ltf_df: Optional[pd.DataFrame] = None,
            default_tp_mode: str = "SPLIT_TP", min_rr: float = sd.MIN_NET_RR) -> Analysis:
    coin = symbol.split("/")[0]
    last = float(df["close"].iloc[-1])
    ts = df.index[-1] if len(df) else None
    try:
        trend = str(sd.htf_trend_series(df).iloc[-1])
    except Exception:  # noqa: BLE001 - dữ liệu quá ngắn
        trend = "sideway"
    eff_trend = htf_trend or trend
    zones = sd.build_zones(df, timeframe, htf_zones) if len(df) >= 20 else []
    zones = sorted(zones, key=lambda z: (z.score, z.formed_idx), reverse=True)
    ratio = ind.compute_ratio_metrics(df["close"]) if (is_cross or symbol.upper() == "NIGHT/ADA") else None
    an = Analysis(symbol, timeframe, last, trend, zones, last_ts=ts, ratio_metrics=ratio)

    for z in zones:
        if z.grade not in ("S", "A") or not _is_valid_side(z, last):
            continue
        tp2 = sd.find_tp2(z, zones, df, sl_buffer_atr=sl_buffer_atr, min_rr=min_rr, swing_lookback=SWING_LOOKBACK)
        if tp2 is None:
            continue
        sig = sd.build_signal(
            z, symbol, tp2, sl_buffer_atr=sl_buffer_atr, b_zones=zones,
            htf_trend=eff_trend, tp_mode=default_tp_mode,
        )
        sig.note = f"dist={zone_distance_pct(z, last):+.1f}%"
        an.signals.append(sig)

    if with_range is None:
        with_range = timeframe in rng.CYCLE_CAP and rng.range_regime_ok(df)
    if with_range and len(df) >= rng.MIN_LEN + 12:
        box = rng.find_active_range_box(df, timeframe, coin)
        if box is not None:
            an.box = box
            if rng.cycle_allowed(box):
                dev_sides = set()
                if ltf_df is not None and len(ltf_df) > 0:
                    dev = rng.box_deviation_signal(box, ltf_df, symbol, htf_trend=eff_trend)
                    if dev is not None:
                        an.signals.append(dev)
                        dev_sides.add(dev.side)
                for side in ("long", "short"):
                    if side in dev_sides:
                        continue
                    s = rng.box_limit_signal(box, symbol, side, htf_trend=eff_trend)
                    if s is not None:
                        an.signals.append(s)
    return an


def radar_signals(an: Analysis, proximal_max_pct: Optional[float] = None,
                  min_rr: float = sd.MIN_NET_RR,
                  allowed_engines: Optional[Sequence[str]] = None) -> List[Signal]:
    """Bộ lọc Radar: S/A, Net R:R >= min_rr, Proximal cách giá trong [1.5%, max] (1h: 1–4%);
    Range Box: đã qua bộ lọc % lãi + Net R:R trong range_engine."""
    lo, hi = RADAR_DIST_PCT.get(an.timeframe, (DEFAULT_RADAR_RANGE[0], proximal_max_pct or DEFAULT_RADAR_RANGE[1]))
    out: List[Signal] = []
    for s in an.signals:
        if allowed_engines is not None and s.engine not in allowed_engines:
            continue
        if s.engine == "RANGE":
            out.append(s)
            continue
        if not sd.passes_radar_filter(s, min_rr=min_rr):
            continue
        dist = abs(s.entry - an.last_close) / an.last_close * 100.0
        if lo <= dist <= hi:
            out.append(s)
    return out
