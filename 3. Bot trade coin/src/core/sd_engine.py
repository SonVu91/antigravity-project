"""Engine 1: Supply & Demand (thuần toán học, không I/O)."""
from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

from . import indicators as ind
from .models import Signal, Zone

BASE_MAX_BODY_ATR = 0.6
BASE_MAX_LEN = 3
IMPULSE_MAX_LEN = 2
IMPULSE_MIN_BODY_ATR = 1.5
IMPULSE_MAX_OPP_WICK = 0.25
IMPULSE_MIN_VOL_MULT = 1.5
MAX_THICKNESS_ATR = 2.5
MAX_AGE = 250
BOS_WINDOW = 8
MERGE_GAP_ATR = 0.5
MIN_NET_RR = 1.8
DEFAULT_SL_BUFFER_ATR = 0.15  # giá trị mặc định; nguồn chính: config/pairs.yaml -> sd.sl_buffer_atr


# ---------------------------------------------------------------- Xu hướng HTF
def htf_trend_series(htf: pd.DataFrame) -> pd.Series:
    """Xu hướng từng nến HTF, đã `shift(1)` để không nhìn trước tương lai."""
    close = htf["close"]
    e50 = ind.ema(close, 50)
    e200 = ind.ema(close, 200)
    adx_ = ind.adx(htf)["adx"]
    bull = (close > e200) & (e50 > e200) & (adx_ >= 20)
    bear = (close < e200) & (e50 < e200) & (adx_ >= 20)
    trend = pd.Series("sideway", index=htf.index, dtype=object)
    trend[bull] = "bullish"
    trend[bear] = "bearish"
    return trend.shift(1).fillna("sideway")


def align_trend_to_ltf(trend: pd.Series, ltf_index: pd.Index) -> pd.Series:
    return trend.reindex(trend.index.union(ltf_index)).ffill().reindex(ltf_index).fillna("sideway")


# ------------------------------------------------------------------ Touch / Flip
def _scan_touches(low, high, close, kind: str, prox: float, dist: float, start: int) -> Tuple[int, Optional[int]]:
    """Đếm số lần chạm (mỗi lần vào vùng = 1) và nến phá vùng (close vượt distal)."""
    touches, inside = 0, False
    for t in range(start, len(close)):
        if kind == "demand":
            broken = close[t] < dist
            touched = low[t] <= prox
        else:
            broken = close[t] > dist
            touched = high[t] >= prox
        if broken:
            return touches, t
        if touched and not inside:
            touches += 1
        inside = touched
    return touches, None


def recount_touches(df: pd.DataFrame, zone: Zone) -> int:
    t, _ = _scan_touches(df["low"].to_numpy(), df["high"].to_numpy(), df["close"].to_numpy(),
                         zone.kind, zone.proximal, zone.distal, zone.formed_idx + 1)
    return t


# ------------------------------------------------------------------ Phát hiện vùng
def detect_zones(df: pd.DataFrame, timeframe: str) -> List[Zone]:
    n = len(df)
    o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    v = df["volume"].to_numpy(dtype=float)
    atr_ = ind.atr(df).to_numpy()
    vsma = ind.sma(df["volume"], 20).to_numpy()
    left, right = ind.PIVOT_PARAMS[timeframe]
    cp = ind.confirmed_pivots(df, left, right)
    ph_c, pl_c = cp["pivot_high"].to_numpy(), cp["pivot_low"].to_numpy()

    zones: List[Zone] = []
    for j in range(2, n):  # j = nến Impulse đầu tiên
        a = atr_[j - 1]
        if np.isnan(a) or a <= 0 or np.isnan(vsma[j - 1]):
            continue
        # Base: 1-3 nến liền trước j, thân <= 0.6 ATR (lấy cụm dài nhất hợp lệ)
        blen = 0
        for k in range(1, BASE_MAX_LEN + 1):
            idx = j - k
            if idx < 0 or abs(c[idx] - o[idx]) > BASE_MAX_BODY_ATR * a:
                break
            blen = k
        if blen == 0:
            continue
        direction = 1 if c[j] > o[j] else -1 if c[j] < o[j] else 0
        if direction == 0 or v[j] < IMPULSE_MIN_VOL_MULT * vsma[j - 1]:
            continue
        imp_end, body_sum = None, 0.0
        for k in range(1, IMPULSE_MAX_LEN + 1):
            t = j + k - 1
            if t >= n:
                break
            d = 1 if c[t] > o[t] else -1 if c[t] < o[t] else 0
            rng = h[t] - l[t]
            if d != direction or rng <= 0:
                break
            opp = (h[t] - c[t]) if direction == 1 else (c[t] - l[t])
            if opp / rng >= IMPULSE_MAX_OPP_WICK:
                break
            body_sum += abs(c[t] - o[t])
            if body_sum >= IMPULSE_MIN_BODY_ATR * a:
                imp_end = t
                break
        if imp_end is None:
            continue
        b0, b1 = j - blen, j - 1
        bodies_top = np.maximum(o[b0:b1 + 1], c[b0:b1 + 1])
        bodies_bot = np.minimum(o[b0:b1 + 1], c[b0:b1 + 1])
        if direction == 1:
            kind, prox, dist = "demand", float(bodies_top.max()), float(l[b0:b1 + 1].min())
            ref = ph_c[b1]
            bos = (not np.isnan(ref)) and bool(
                (c[j:min(n, b1 + 1 + BOS_WINDOW)] > ref).any())
        else:
            kind, prox, dist = "supply", float(bodies_bot.min()), float(h[b0:b1 + 1].max())
            ref = pl_c[b1]
            bos = (not np.isnan(ref)) and bool(
                (c[j:min(n, b1 + 1 + BOS_WINDOW)] < ref).any())
        if abs(prox - dist) > MAX_THICKNESS_ATR * a or (n - 1 - imp_end) > MAX_AGE:
            continue
        z = Zone(kind, timeframe, prox, dist, b0, b1, imp_end, atr=float(a),
                 impulse_ratio=float(body_sum / a), bos=bos)
        touches, broken_at = _scan_touches(l, h, c, kind, prox, dist, imp_end + 1)
        if broken_at is None:
            z.touch_count = touches
            zones.append(z)
        else:
            fz = make_flip_zone(df, z, broken_at)
            if fz is not None:
                zones.append(fz)
    return zones


def make_flip_zone(df: pd.DataFrame, zone: Zone, broken_at: int) -> Optional[Zone]:
    """Vùng bị phá (close vượt distal) → đảo vai trò (supply↔demand)."""
    new_kind = "supply" if zone.kind == "demand" else "demand"
    # proximal mới = biên gần giá hiện tại nhất = distal cũ
    fz = Zone(new_kind, zone.timeframe, zone.distal, zone.proximal, zone.start_idx, zone.end_idx,
              broken_at, atr=zone.atr, impulse_ratio=zone.impulse_ratio, bos=False, flip=True)
    touches, again = _scan_touches(df["low"].to_numpy(), df["high"].to_numpy(), df["close"].to_numpy(),
                                   fz.kind, fz.proximal, fz.distal, broken_at + 1)
    if again is not None:
        return None
    fz.touch_count = touches
    return fz


# ------------------------------------------------------------------ Merge / MTF / điểm
def _overlap(a: Zone, b: Zone) -> float:
    return max(0.0, min(a.high, b.high) - max(a.low, b.low))


def mtf_overlap_ratio(zone: Zone, htf_zones: List[Zone]) -> float:
    """Tỷ lệ chiều cao vùng LTF nằm trong vùng HTF cùng chiều (lấy max)."""
    if zone.height <= 0:
        return 0.0
    best = 0.0
    for hz in htf_zones:
        if hz.kind == zone.kind:
            best = max(best, _overlap(zone, hz) / zone.height)
    return min(best, 1.0)


def grade_from_score(score: int) -> str:
    return "S" if score >= 80 else "A" if score >= 65 else "B" if score >= 45 else "C"


def score_zone(zone: Zone, overlap_ratio: Optional[float] = None) -> Zone:
    if overlap_ratio is not None:
        zone.mtf_overlap = overlap_ratio
    fresh = 30 if zone.touch_count == 0 else 15 if zone.touch_count == 1 else 0
    impulse = int(round(25 * min(zone.impulse_ratio / 3.0, 1.0)))
    structure = (15 if zone.bos else 0) + (10 if zone.flip else 0)
    mtf = 20 if zone.mtf_overlap >= 0.5 else 0
    zone.score = fresh + impulse + structure + mtf
    zone.grade = grade_from_score(zone.score)
    return zone


def merge_zones(df: pd.DataFrame, zones: List[Zone]) -> List[Zone]:
    """Gộp vùng cùng chiều chồng lấn / cách < 0.5 ATR, chỉ khi cả hai touch_count <= 1.
    Sau khi gộp: tính lại touch_count và chấm điểm lại."""
    zs = list(zones)
    changed = True
    while changed:
        changed = False
        for i in range(len(zs)):
            for j in range(i + 1, len(zs)):
                a, b = zs[i], zs[j]
                if a.kind != b.kind or a.timeframe != b.timeframe:
                    continue
                if a.touch_count > 1 or b.touch_count > 1:
                    continue
                atr_ = max(a.atr, b.atr)
                gap = max(a.low, b.low) - min(a.high, b.high)  # <0 nếu chồng lấn
                if gap >= MERGE_GAP_ATR * atr_:
                    continue
                lo, hi = min(a.low, b.low), max(a.high, b.high)
                if hi - lo > MAX_THICKNESS_ATR * atr_:
                    continue
                demand = a.kind == "demand"
                m = Zone(a.kind, a.timeframe, hi if demand else lo, lo if demand else hi,
                         min(a.start_idx, b.start_idx), max(a.end_idx, b.end_idx),
                         max(a.formed_idx, b.formed_idx), atr=atr_,
                         impulse_ratio=max(a.impulse_ratio, b.impulse_ratio),
                         bos=a.bos or b.bos, flip=a.flip or b.flip,
                         mtf_overlap=max(a.mtf_overlap, b.mtf_overlap))
                m.touch_count = recount_touches(df, m)
                score_zone(m)
                zs = [z for k, z in enumerate(zs) if k not in (i, j)] + [m]
                changed = True
                break
            if changed:
                break
    return zs


def build_zones(df: pd.DataFrame, timeframe: str, htf_zones: Optional[List[Zone]] = None) -> List[Zone]:
    zones = merge_zones(df, detect_zones(df, timeframe))
    for z in zones:
        score_zone(z, mtf_overlap_ratio(z, htf_zones) if htf_zones is not None else None)
    return zones


# ------------------------------------------------------------------ R:R ròng
def effective_risk_dist(entry: float, sl: float, fee_in: float, fee_out: float, slippage_sl: float) -> float:
    return abs(entry - sl) + entry * fee_in + sl * (fee_out + slippage_sl)


def net_rr(entry: float, sl: float, tp: float, fee_in: float = 0.001, fee_out: float = 0.001,
           slippage_sl: float = 0.0005) -> float:
    reward = abs(tp - entry) - entry * fee_in - tp * fee_out
    risk = effective_risk_dist(entry, sl, fee_in, fee_out, slippage_sl)
    return reward / risk if risk > 0 else 0.0


def blended_rr(entry: float, sl: float, tp1: float, tp2: float, w1: float = 0.6, **fees) -> float:
    return w1 * net_rr(entry, sl, tp1, **fees) + (1 - w1) * net_rr(entry, sl, tp2, **fees)


def find_tp1_zone(zones: List[Zone], side: str, entry: float, tp2: float) -> Optional[float]:
    """TP1 = proximal của vùng cản Hạng B (45–64đ) gần Entry nhất ở chiều đối diện.
    Long -> supply hạng B nằm trong (entry, tp2); Short -> demand hạng B nằm trong (tp2, entry)."""
    best: Optional[float] = None
    for z in zones:
        if z.grade != "B":
            continue
        if side == "long" and z.kind == "supply" and entry < z.proximal < tp2:
            if best is None or z.proximal < best:
                best = z.proximal
        elif side == "short" and z.kind == "demand" and tp2 < z.proximal < entry:
            if best is None or z.proximal > best:
                best = z.proximal
    return best


def find_tp2(zone: Zone, zones: List[Zone], df: pd.DataFrame,
             sl_buffer_atr: float = DEFAULT_SL_BUFFER_ATR, min_rr: float = MIN_NET_RR,
             swing_lookback: int = 100, **fees) -> Optional[float]:
    """TP2: ưu tiên proximal vùng cản đối diện gần nhất nằm giữa Entry và cực trị miễn Net R:R >= min_rr.
    Nếu không có vùng cản đạt R:R: dùng đỉnh/đáy cực trị trừ đệm an toàn 0.3 * ATR_14."""
    long = zone.kind == "demand"
    entry = zone.proximal
    sl = zone.distal - sl_buffer_atr * zone.atr if long else zone.distal + sl_buffer_atr * zone.atr
    seg = df.iloc[-swing_lookback:]
    atr_s = ind.atr(df, 14)
    atr14 = float(atr_s.iloc[-1]) if len(atr_s) and not np.isnan(atr_s.iloc[-1]) else zone.atr
    pad = 0.3 * max(atr14, 0.0)

    if long:
        extreme = float(seg["high"].max())
        candidates = sorted(
            z.proximal for z in zones
            if z.kind == "supply" and entry < z.proximal <= extreme
        )
        for cand in candidates:
            if net_rr(entry, sl, cand, **fees) >= min_rr:
                return cand
        fallback = extreme - pad
        return fallback if fallback > entry else None

    extreme = float(seg["low"].min())
    candidates = sorted(
        (z.proximal for z in zones if z.kind == "demand" and extreme <= z.proximal < entry),
        reverse=True,
    )
    for cand in candidates:
        if net_rr(entry, sl, cand, **fees) >= min_rr:
            return cand
    fallback = extreme + pad
    return fallback if fallback < entry else None


def _sd_quality_multiplier(grade: str, is_counter_trend: bool) -> float:
    if is_counter_trend:
        return 0.5
    return 1.0 if grade == "S" else 0.75 if grade == "A" else 0.5


def build_signal(zone: Zone, symbol: str, tp2: float, sl_buffer_atr: float = DEFAULT_SL_BUFFER_ATR,
                 tp1: Optional[float] = None, b_zones: Optional[List[Zone]] = None,
                 htf_trend: str = "sideway", tp_mode: str = "SPLIT_TP", **fees) -> Signal:
    """sl_buffer_atr lấy từ config/pairs.yaml (sd.sl_buffer_atr) do tầng gọi truyền vào.
    TP1: ưu tiên vùng cản Hạng B gần nhất (b_zones); fallback điểm giữa Entry–TP2."""
    long = zone.kind == "demand"
    side = "long" if long else "short"
    entry = zone.proximal
    sl = zone.distal - sl_buffer_atr * zone.atr if long else zone.distal + sl_buffer_atr * zone.atr
    tp2_rr = net_rr(entry, sl, tp2, **fees)
    if tp_mode == "SINGLE_TP":
        tp1 = None
        b_rr = tp2_rr
    else:
        if tp1 is None and b_zones:
            tp1 = find_tp1_zone(b_zones, side, entry, tp2)
        if tp1 is None:
            tp1 = entry + (tp2 - entry) / 2.0
        b_rr = blended_rr(entry, sl, tp1, tp2, **fees)
    is_counter = (side == "long" and htf_trend == "bearish") or (side == "short" and htf_trend == "bullish")
    profit_pct = abs(tp2 - entry) / entry * 100.0 if entry > 0 else 0.0
    return Signal(symbol=symbol, timeframe=zone.timeframe, engine="SD", side=side,
                  entry=entry, sl=sl, tp1=tp1, tp2=tp2,
                  net_rr=tp2_rr, blended_rr=b_rr, tp2_rr=tp2_rr,
                  grade=zone.grade, score=zone.score,
                  grade_label=f"Hạng {zone.grade} ({zone.score}đ)",
                  mode="ZONE", tp_mode=tp_mode,
                  quality_multiplier=_sd_quality_multiplier(zone.grade, is_counter),
                  is_counter_trend=is_counter, expected_profit_pct=profit_pct)


def is_tier2_zone(zone: Zone, min_score: int = 58) -> bool:
    """Vùng Tier 2 Tactical: chưa chạm (touch=0) + phá cấu trúc (BOS) hạng B (>= min_score)."""
    return zone.grade == "B" and zone.score >= min_score and zone.touch_count == 0 and zone.bos


def passes_radar_filter(
    sig: Signal,
    min_rr: float = MIN_NET_RR,
    allow_tier2: bool = False,
    tier2_min_score: int = 58,
) -> bool:
    if sig.net_rr < min_rr:
        return False
    if sig.grade in ("S", "A"):
        return True
    if allow_tier2 and sig.grade == "B" and sig.score >= tier2_min_score and "TIER2" in (sig.note or ""):
        return True
    return False
