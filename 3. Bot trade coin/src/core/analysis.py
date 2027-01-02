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
            default_tp_mode: str = "SPLIT_TP", min_rr: float = sd.MIN_NET_RR,
            enable_tier2: bool = False, tier2_min_score: int = 58,
            tier2_quality_multiplier: float = 0.35) -> Analysis:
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
        is_core = z.grade in ("S", "A")
        is_t2 = enable_tier2 and sd.is_tier2_zone(z, min_score=tier2_min_score)
        if (not is_core and not is_t2) or not _is_valid_side(z, last):
            continue
        tp2 = sd.find_tp2(z, zones, df, sl_buffer_atr=sl_buffer_atr, min_rr=min_rr, swing_lookback=SWING_LOOKBACK)
        if tp2 is None:
            continue
        sig = sd.build_signal(
            z, symbol, tp2, sl_buffer_atr=sl_buffer_atr, b_zones=zones,
            htf_trend=eff_trend, tp_mode=default_tp_mode,
        )
        if is_t2:
            sig.quality_multiplier = float(tier2_quality_multiplier)
            sig.grade_label = f"Tier 2 · B+ ({z.score}đ)"
            sig.note = f"TIER2 dist={zone_distance_pct(z, last):+.1f}%"
        else:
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
                  allowed_engines: Optional[Sequence[str]] = None,
                  allow_tier2: bool = False,
                  tier2_min_score: int = 58) -> List[Signal]:
    """Bộ lọc Radar: S/A (và Tier 2 B+ tươi+BOS nếu bật), Net R:R >= min_rr, Proximal cách giá trong [1.5%, max];
    Range Box: đã qua bộ lọc % lãi + Net R:R trong range_engine."""
    lo, hi = RADAR_DIST_PCT.get(an.timeframe, (DEFAULT_RADAR_RANGE[0], proximal_max_pct or DEFAULT_RADAR_RANGE[1]))
    out: List[Signal] = []
    for s in an.signals:
        if allowed_engines is not None and s.engine not in allowed_engines:
            continue
        if s.engine == "RANGE":
            out.append(s)
            continue
        if not sd.passes_radar_filter(s, min_rr=min_rr, allow_tier2=allow_tier2, tier2_min_score=tier2_min_score):
            continue
        dist = abs(s.entry - an.last_close) / an.last_close * 100.0
        if lo <= dist <= hi:
            out.append(s)
    return out


def near_miss_zones(
    an: Analysis,
    proximal_max_pct: Optional[float] = None,
    min_rr: float = sd.MIN_NET_RR,
    allowed_engines: Optional[Sequence[str]] = None,
    allow_tier2: bool = False,
    tier2_min_score: int = 58,
    watch_min_score: int = 55,
    max_items: int = 2,
) -> List[Tuple[Zone, float, str]]:
    """Tìm các vùng S&D tiềm năng sát nút (chỉ để quan sát ở Topic 1, không phát lệnh Topic 2).

    Trả về danh sách (Zone, dist_pct_signed, reason) đã lọc trùng với kèo đã đạt Radar.
    """
    passed = radar_signals(
        an, proximal_max_pct=proximal_max_pct, min_rr=min_rr,
        allowed_engines=allowed_engines, allow_tier2=allow_tier2, tier2_min_score=tier2_min_score,
    )
    passed_entries = {(s.side, round(s.entry, 8)) for s in passed if s.engine == "SD"}
    sig_by_entry = {
        (s.side, round(s.entry, 8)): s
        for s in an.signals
        if s.engine == "SD"
    }

    lo, hi = RADAR_DIST_PCT.get(an.timeframe, (DEFAULT_RADAR_RANGE[0], proximal_max_pct or DEFAULT_RADAR_RANGE[1]))
    hi_watch = hi * 1.5
    candidates: List[Tuple[Zone, float, str]] = []
    for z in an.zones:
        if z.score < watch_min_score or z.touch_count > 1 or not _is_valid_side(z, an.last_close):
            continue
        side = "long" if z.kind == "demand" else "short"
        key = (side, round(z.proximal, 8))
        if key in passed_entries:
            continue
        d_signed = zone_distance_pct(z, an.last_close)
        d_abs = abs(d_signed)
        if d_abs > hi_watch:
            continue
        sig = sig_by_entry.get(key)
        if sig is not None and sig.net_rr < min_rr:
            reason = f"R:R {sig.net_rr:.1f} < {min_rr:.1f}"
        elif d_abs < lo:
            reason = f"sát giá ({d_abs:.1f}% < {lo:.1f}%)"
        elif d_abs > hi:
            reason = f"hơi xa ({d_abs:.1f}% > {hi:.1f}%)"
        elif z.grade == "B":
            reason = "hạng B sát nút"
        else:
            reason = "chưa đạt R:R"
        candidates.append((z, d_signed, reason))

    candidates.sort(key=lambda item: (-item[0].score, abs(item[1])))
    return candidates[:max_items]
