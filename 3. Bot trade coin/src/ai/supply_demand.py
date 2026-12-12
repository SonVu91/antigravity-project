"""
Supply & Demand (S&D) Core Analysis Engine
Implements institutional Supply and Demand zone detection:
- Patterns: Drop-Base-Rally (DBR), Rally-Base-Drop (RBD), Rally-Base-Rally (RBR), Drop-Base-Drop (DBD)
- Extended Range Candle (ERC) / Imbalance detection
- Freshness tracking: Fresh (Unmitigated), Tested, Violated
- Quality Scoring (0 - 100)
- Confirmation signal generation (Pinbar, Engulfing at proximal boundary)
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Any, Optional, Tuple
import numpy as np


class ZoneType(str, Enum):
    SUPPLY = "SUPPLY"
    DEMAND = "DEMAND"


class ZonePattern(str, Enum):
    DBR = "DBR"  # Drop - Base - Rally (Demand Reversal)
    RBR = "RBR"  # Rally - Base - Rally (Demand Continuation)
    RBD = "RBD"  # Rally - Base - Drop (Supply Reversal)
    DBD = "DBD"  # Drop - Base - Drop (Supply Continuation)


class ZoneStatus(str, Enum):
    FRESH = "FRESH"          # Chưa bị chạm lần nào (Tươi mới - Uy tín cao nhất)
    TESTED = "TESTED"        # Đã bị test 1 lần (Đã giảm áp lực cung/cầu)
    EXHAUSTED = "EXHAUSTED"  # Đã bị test nhiều lần (Dễ bị đục thủng)
    VIOLATED = "VIOLATED"    # Đã bị phá vỡ hoàn toàn qua Distal Line


@dataclass
class SDZone:
    id: str
    zone_type: ZoneType
    pattern: ZonePattern
    proximal: float           # Mức giá biên trước (điểm đón / entry line)
    distal: float             # Mức giá biên sau (điểm cắt lỗ / stop line)
    creation_index: int       # Vị trí nến tạo vùng
    creation_time: Any        # Thời điểm tạo vùng
    base_candle_count: int    # Số nến tại base
    score: float = 0.0        # Điểm chất lượng vùng (0 - 100)
    status: ZoneStatus = ZoneStatus.FRESH
    test_count: int = 0       # Số lần giá chạm vào vùng
    last_test_index: Optional[int] = None
    breakout_volume: float = 0.0

    @property
    def width(self) -> float:
        """Độ rộng biên độ giá của vùng"""
        return abs(self.distal - self.proximal)

    @property
    def mid_price(self) -> float:
        return (self.proximal + self.distal) / 2.0


@dataclass
class HTFContext:
    mid_timeframe: str
    macro_timeframe: str
    mid_trend: str           # "BULLISH", "SIDEWAY", "BEARISH"
    macro_trend: str         # "BULLISH", "SIDEWAY", "BEARISH"
    overall_trend: str       # "BULLISH", "SIDEWAY", "BEARISH"
    range_position_pct: float  # 0..100% within macro range
    price_zone: str          # "DEEP_DISCOUNT", "DISCOUNT", "EQUILIBRIUM", "PREMIUM"
    range_low: float = 0.0
    range_high: float = 0.0
    htf_supply_proximal: Optional[float] = None
    htf_demand_proximal: Optional[float] = None


@dataclass
class SDSignal:
    symbol: str
    timeframe: str
    action: str              # "BUY", "SELL", "HOLD"
    current_price: float
    nearest_demand: Optional[SDZone] = None
    nearest_supply: Optional[SDZone] = None
    entry_price: float = 0.0
    stop_loss: float = 0.0
    take_profit: float = 0.0
    risk_reward: float = 0.0
    reason: str = ""
    active_zones: List[SDZone] = field(default_factory=list)
    triggered_zone_id: Optional[str] = None
    sell_ratio: float = 1.0  # 0.5 = partial take-profit, 1.0 = full close
    htf_context: Optional[HTFContext] = None


HTF_MAPPING: Dict[str, Tuple[str, str]] = {
    "1m": ("5m", "15m"),
    "5m": ("15m", "1h"),
    "15m": ("1h", "4h"),
    "30m": ("2h", "1d"),
    "1h": ("4h", "1d"),
    "2h": ("6h", "1d"),
    "4h": ("1d", "1w"),
    "6h": ("1d", "1w"),
    "8h": ("1d", "1w"),
    "12h": ("1d", "1w"),
    "1d": ("1w", "1w"),
}


class SupplyDemandDetector:
    """
    Phát hiện và quản lý Vùng Cung - Cầu chuyên sâu theo chuẩn Fimi S&D / SMC
    """

    def __init__(
        self,
        atr_period: int = 14,
        base_body_ratio_max: float = 0.55,    # Thân nến base <= 55% toàn bộ nến
        erc_atr_multiplier: float = 1.3,      # Nến bứt phá (ERC) có thân >= 1.3x ATR
        max_base_candles: int = 4,            # Số nến base tối đa
        zone_buffer_atr_mult: float = 0.5,    # Đệm an toàn SL theo ATR
    ):
        self.atr_period = atr_period
        self.base_body_ratio_max = base_body_ratio_max
        self.erc_atr_multiplier = erc_atr_multiplier
        self.max_base_candles = max_base_candles
        self.zone_buffer_atr_mult = zone_buffer_atr_mult

    def calculate_atr(self, candles: List[Dict[str, Any]]) -> List[float]:
        """Tính toán Average True Range (ATR)"""
        if len(candles) < 2:
            return [0.0] * len(candles)

        highs = np.array([c["high"] for c in candles], dtype=float)
        lows = np.array([c["low"] for c in candles], dtype=float)
        closes = np.array([c["close"] for c in candles], dtype=float)

        tr = np.zeros(len(candles))
        tr[0] = highs[0] - lows[0]

        for i in range(1, len(candles)):
            hl = highs[i] - lows[i]
            hc = abs(highs[i] - closes[i - 1])
            lc = abs(lows[i] - closes[i - 1])
            tr[i] = max(hl, hc, lc)

        atr = np.zeros(len(candles))
        # Initial Simple MA for ATR
        if len(candles) >= self.atr_period:
            atr[self.atr_period - 1] = np.mean(tr[: self.atr_period])
            for i in range(self.atr_period, len(candles)):
                atr[i] = (atr[i - 1] * (self.atr_period - 1) + tr[i]) / self.atr_period
            # Fill early values
            for i in range(self.atr_period - 1):
                atr[i] = atr[self.atr_period - 1]
        else:
            atr[:] = np.mean(tr)

        return atr.tolist()

    def detect_zones(
        self,
        candles: List[Dict[str, Any]],
        symbol: str = "UNKNOWN",
        timeframe: str = "1h",
    ) -> List[SDZone]:
        """
        Quét toàn bộ chuỗi nến và phát hiện các Vùng Cung - Cầu.
        Đồng thời theo dõi tiến trình kiểm tra (Fresh/Tested/Violated) tới nến hiện tại.
        """
        n = len(candles)
        if n < self.atr_period + 5:
            return []

        atr = self.calculate_atr(candles)
        volumes = [c.get("volume", 0.0) for c in candles]
        avg_vol = np.mean(volumes) if volumes else 1.0

        raw_zones: List[SDZone] = []

        # Quét qua từng nến để tìm Base và Breakout
        for i in range(2, n - 1):
            curr_atr = atr[i]
            if curr_atr <= 0:
                continue

            # Nến Leg-out (Breakout): nến bứt phá mạnh ra khỏi vùng
            out_c = candles[i]
            out_body = abs(out_c["close"] - out_c["open"])
            is_bullish_breakout = (out_c["close"] > out_c["open"]) and (out_body >= self.erc_atr_multiplier * curr_atr)
            is_bearish_breakout = (out_c["close"] < out_c["open"]) and (out_body >= self.erc_atr_multiplier * curr_atr)

            if not (is_bullish_breakout or is_bearish_breakout):
                continue

            # Tìm 1 đến max_base_candles nến Base trước nến Breakout
            for base_len in range(1, self.max_base_candles + 1):
                base_start = i - base_len
                if base_start < 1:
                    break

                base_candles = candles[base_start:i]
                leg_in_c = candles[base_start - 1]

                # Kiểm tra tính hợp lệ của cụm Base (nến thân hẹp hoặc doji)
                is_valid_base = True
                for bc in base_candles:
                    b_body = abs(bc["close"] - bc["open"])
                    b_range = max(bc["high"] - bc["low"], 1e-8)
                    if (b_body / b_range) > self.base_body_ratio_max and (b_body > curr_atr * 0.9):
                        is_valid_base = False
                        break

                if not is_valid_base:
                    continue

                # Nhận diện Pattern
                leg_in_drop = leg_in_c["close"] < leg_in_c["open"]
                leg_in_rally = leg_in_c["close"] > leg_in_c["open"]

                zone_type = None
                pattern = None

                if is_bullish_breakout:
                    zone_type = ZoneType.DEMAND
                    pattern = ZonePattern.DBR if leg_in_drop else ZonePattern.RBR
                elif is_bearish_breakout:
                    zone_type = ZoneType.SUPPLY
                    pattern = ZonePattern.RBD if leg_in_rally else ZonePattern.DBD

                if not zone_type or not pattern:
                    continue

                # Xác định Proximal Line và Distal Line
                base_highs = [bc["high"] for bc in base_candles]
                base_lows = [bc["low"] for bc in base_candles]
                base_bodies_top = [max(bc["open"], bc["close"]) for bc in base_candles]
                base_bodies_bottom = [min(bc["open"], bc["close"]) for bc in base_candles]

                if zone_type == ZoneType.DEMAND:
                    proximal = max(base_bodies_top)     # Mép trên của Demand Zone
                    distal = min(base_lows)              # Mép dưới thấp nhất
                else:
                    proximal = min(base_bodies_bottom)  # Mép dưới của Supply Zone
                    distal = max(base_highs)             # Mép trên cao nhất

                if abs(distal - proximal) <= 0:
                    continue

                # Tính điểm chất lượng ban đầu
                vol_ratio = (out_c.get("volume", 0) / avg_vol) if avg_vol > 0 else 1.0
                departure_ratio = out_body / curr_atr

                score = 50.0
                score += min(departure_ratio * 10, 25.0)     # Lực thoát nến càng mạnh điểm càng cao
                score += min(vol_ratio * 10, 15.0)          # Volume nổ
                if base_len == 1:
                    score += 10.0                           # Base 1 nến phản ứng nhanh nhất

                c_time = out_c.get("timestamp", out_c.get("time", ""))
                if c_time:
                    zone_id = f"{symbol}_{timeframe}_{zone_type.value}_{c_time}"
                else:
                    zone_id = f"{symbol}_{timeframe}_{zone_type.value}_{proximal:.5f}_{distal:.5f}"
                zone = SDZone(
                    id=zone_id,
                    zone_type=zone_type,
                    pattern=pattern,
                    proximal=float(proximal),
                    distal=float(distal),
                    creation_index=i,
                    creation_time=c_time,
                    base_candle_count=base_len,
                    score=min(score, 100.0),
                    breakout_volume=float(out_c.get("volume", 0)),
                )
                raw_zones.append(zone)
                break  # Khi đã tìm được base phù hợp cho breakout này thì dừng tìm base dài hơn

        # Lọc trạng thái và độ tươi mới (Freshness) bằng cách kiểm tra các nến tiếp theo
        active_zones: List[SDZone] = []
        for zone in raw_zones:
            self._update_zone_status(zone, candles)
            # Chỉ giữ các vùng chưa bị phá vỡ (Fresh hoặc Tested)
            if zone.status != ZoneStatus.VIOLATED:
                active_zones.append(zone)

        # Hợp nhất các vùng quá sát nhau (Deduplicate / Merge overlapping zones)
        merged_zones = self._merge_overlapping_zones(active_zones)
        return merged_zones

    def _update_zone_status(self, zone: SDZone, candles: List[Dict[str, Any]]) -> None:
        """Kiểm tra diễn biến giá sau khi vùng được tạo để cập nhật trạng thái Fresh, Tested, Violated"""
        n = len(candles)
        test_count = 0

        for k in range(zone.creation_index + 1, n):
            c = candles[k]
            high = c["high"]
            low = c["low"]
            close = c["close"]

            if zone.zone_type == ZoneType.DEMAND:
                # Nếu giá đâm thủng mép Distal -> Bị phá vỡ (Violated)
                if close < zone.distal:
                    zone.status = ZoneStatus.VIOLATED
                    return
                # Nếu giá chạm vào vùng giữa Proximal và Distal -> Đã bị Test
                if low <= zone.proximal:
                    test_count += 1
                    zone.last_test_index = k
            elif zone.zone_type == ZoneType.SUPPLY:
                # Nếu giá đâm thủng mép Distal -> Bị phá vỡ (Violated)
                if close > zone.distal:
                    zone.status = ZoneStatus.VIOLATED
                    return
                # Nếu giá chạm vào vùng giữa Proximal và Distal -> Đã bị Test
                if high >= zone.proximal:
                    test_count += 1
                    zone.last_test_index = k

        zone.test_count = test_count
        if test_count == 0:
            zone.status = ZoneStatus.FRESH
            zone.score = min(zone.score + 15.0, 100.0)
        elif test_count == 1:
            zone.status = ZoneStatus.TESTED
        else:
            zone.status = ZoneStatus.EXHAUSTED
            zone.score = max(zone.score - 20.0, 10.0)

    def _merge_overlapping_zones(self, zones: List[SDZone]) -> List[SDZone]:
        """Gộp các vùng cùng loại bị trùng lặp hoặc lồng vào nhau, giữ lại vùng có score cao hơn"""
        if not zones:
            return []

        # Sắp xếp theo score giảm dần
        sorted_zones = sorted(zones, key=lambda z: z.score, reverse=True)
        final_zones: List[SDZone] = []

        for candidate in sorted_zones:
            overlap = False
            for existing in final_zones:
                if candidate.zone_type == existing.zone_type:
                    # Kiểm tra độ chồng lấn biên độ
                    c_low, c_high = min(candidate.proximal, candidate.distal), max(candidate.proximal, candidate.distal)
                    e_low, e_high = min(existing.proximal, existing.distal), max(existing.proximal, existing.distal)

                    if not (c_high < e_low or c_low > e_high):
                        overlap = True
                        break
            if not overlap:
                final_zones.append(candidate)

        return sorted(final_zones, key=lambda z: z.proximal)

    def analyze(
        self,
        candles: List[Dict[str, Any]],
        symbol: str,
        timeframe: str = "1h",
    ) -> SDSignal:
        """
        Phân tích toàn diện: tìm Vùng Cung - Cầu gần nhất, kiểm tra nến xác nhận
        và đưa ra khuyến nghị Mua/Bán kèm Stop-Loss & Take-Profit tối ưu.
        """
        if not candles or len(candles) < 20:
            return SDSignal(
                symbol=symbol,
                timeframe=timeframe,
                action="HOLD",
                current_price=candles[-1]["close"] if candles else 0.0,
                reason="Không đủ dữ liệu nến để phân tích S&D",
            )

        current_price = candles[-1]["close"]
        atr_list = self.calculate_atr(candles)
        curr_atr = atr_list[-1] if atr_list else (current_price * 0.01)

        zones = self.detect_zones(candles, symbol=symbol, timeframe=timeframe)

        # Lọc Vùng Cầu gần nhất ở dưới giá hiện tại
        demand_zones = [
            z for z in zones
            if z.zone_type == ZoneType.DEMAND and z.proximal <= current_price * 1.015
        ]
        # Lọc Vùng Cung gần nhất ở trên giá hiện tại
        supply_zones = [
            z for z in zones
            if z.zone_type == ZoneType.SUPPLY and z.proximal >= current_price * 0.985
        ]

        nearest_demand = max(demand_zones, key=lambda z: z.proximal) if demand_zones else None
        nearest_supply = min(supply_zones, key=lambda z: z.proximal) if supply_zones else None

        action = "HOLD"
        entry_price = current_price
        stop_loss = 0.0
        take_profit = 0.0
        rr_ratio = 0.0
        reason = "Giá đang dao động giữa các vùng Cung - Cầu. Chưa có tín hiệu xác nhận."

        # Kiểm tra điều kiện BUY tại Vùng Cầu (Demand Zone)
        if nearest_demand:
            dist_to_demand = (current_price - nearest_demand.proximal) / current_price
            # Giá đang ở trong hoặc rất gần biên trên của Demand Zone (< 0.8% hoặc đang chạm)
            in_or_near_demand = nearest_demand.distal * 0.998 <= current_price <= nearest_demand.proximal * 1.008

            if in_or_near_demand:
                # Kiểm tra nến xác nhận đảo chiều (Pinbar hoặc Bullish Reversal)
                is_confirmed, conf_type = self._check_bullish_confirmation(candles[-2:])
                if is_confirmed or nearest_demand.status == ZoneStatus.FRESH:
                    action = "BUY"
                    entry_price = current_price
                    stop_loss = nearest_demand.distal - (self.zone_buffer_atr_mult * curr_atr)
                    risk = max(entry_price - stop_loss, 1e-6)

                    # TP đặt tại Vùng Cung gần nhất hoặc tỷ lệ 1:2.5
                    if nearest_supply:
                        take_profit = nearest_supply.proximal * 0.998
                        reward = take_profit - entry_price
                        rr_ratio = round(reward / risk, 2)
                    else:
                        take_profit = entry_price + (risk * 2.5)
                        rr_ratio = 2.5

                    reason = (
                        f"Giá phản ứng tại Vùng Cầu {nearest_demand.pattern.value} "
                        f"[{nearest_demand.distal:.4f} - {nearest_demand.proximal:.4f}] "
                        f"({nearest_demand.status.value}). Tín hiệu: {conf_type}. R:R = {rr_ratio}:1"
                    )

        # Kiểm tra điều kiện SELL / CHỐT LỜI tại Vùng Cung (Supply Zone)
        if action == "HOLD" and nearest_supply:
            in_or_near_supply = nearest_supply.proximal * 0.992 <= current_price <= nearest_supply.distal * 1.002

            if in_or_near_supply:
                is_confirmed, conf_type = self._check_bearish_confirmation(candles[-2:])
                if is_confirmed or nearest_supply.status == ZoneStatus.FRESH:
                    action = "SELL"
                    entry_price = current_price
                    stop_loss = nearest_supply.distal + (self.zone_buffer_atr_mult * curr_atr)
                    risk = max(stop_loss - entry_price, 1e-6)

                    if nearest_demand:
                        take_profit = nearest_demand.proximal * 1.002
                        reward = entry_price - take_profit
                        rr_ratio = round(reward / risk, 2)
                    else:
                        take_profit = entry_price - (risk * 2.5)
                        rr_ratio = 2.5

                    reason = (
                        f"Giá tiếp cận Vùng Cung {nearest_supply.pattern.value} "
                        f"[{nearest_supply.proximal:.4f} - {nearest_supply.distal:.4f}] "
                        f"({nearest_supply.status.value}). Tín hiệu: {conf_type}. R:R = {rr_ratio}:1"
                    )

        return SDSignal(
            symbol=symbol,
            timeframe=timeframe,
            action=action,
            current_price=current_price,
            nearest_demand=nearest_demand,
            nearest_supply=nearest_supply,
            entry_price=round(entry_price, 6),
            stop_loss=round(stop_loss, 6),
            take_profit=round(take_profit, 6),
            risk_reward=rr_ratio,
            reason=reason,
            active_zones=zones,
        )

    def _check_bullish_confirmation(self, recent_candles: List[Dict[str, Any]]) -> Tuple[bool, str]:
        """Kiểm tra nến đảo chiều tăng (Pinbar rút chân hoặc Bullish Engulfing)"""
        if len(recent_candles) < 1:
            return False, ""

        c = recent_candles[-1]
        c_range = max(c["high"] - c["low"], 1e-8)
        body = abs(c["close"] - c["open"])
        lower_wick = min(c["open"], c["close"]) - c["low"]

        # Bullish Pinbar: Râu nến dưới dài hơn 50% toàn bộ cây nến
        if (lower_wick / c_range) >= 0.5:
            return True, "Bullish Pinbar rút chân"

        # Bullish Engulfing
        if len(recent_candles) >= 2:
            prev = recent_candles[-2]
            if (prev["close"] < prev["open"]) and (c["close"] > c["open"]) and (c["close"] >= prev["open"]):
                return True, "Bullish Engulfing nhấn chìm tăng"

        return False, "Chờ xác nhận"

    def _check_bearish_confirmation(self, recent_candles: List[Dict[str, Any]]) -> Tuple[bool, str]:
        """Kiểm tra nến đảo chiều giảm (Pinbar rút đầu hoặc Bearish Engulfing)"""
        if len(recent_candles) < 1:
            return False, ""

        c = recent_candles[-1]
        c_range = max(c["high"] - c["low"], 1e-8)
        upper_wick = c["high"] - max(c["open"], c["close"])

        # Bearish Pinbar: Râu nến trên dài hơn 50%
        if (upper_wick / c_range) >= 0.5:
            return True, "Bearish Pinbar từ chối giá"

        # Bearish Engulfing
        if len(recent_candles) >= 2:
            prev = recent_candles[-2]
            if (prev["close"] > prev["open"]) and (c["close"] < c["open"]) and (c["close"] <= prev["open"]):
                return True, "Bearish Engulfing nhấn chìm giảm"

        return False, "Chờ xác nhận"

    @staticmethod
    def get_higher_timeframes(timeframe: str) -> Tuple[str, str]:
        """Return (mid_tf, macro_tf) higher timeframes for top-down S&D trend analysis."""
        return HTF_MAPPING.get(timeframe.lower().strip(), ("4h", "1d"))

    @staticmethod
    def _calc_ema(values: np.ndarray, period: int) -> np.ndarray:
        if len(values) == 0:
            return np.array([])
        alpha = 2.0 / (period + 1.0)
        ema = np.zeros(len(values), dtype=float)
        ema[0] = values[0]
        for i in range(1, len(values)):
            ema[i] = alpha * values[i] + (1.0 - alpha) * ema[i - 1]
        return ema

    def _classify_single_tf_trend(self, candles: List[Dict[str, Any]]) -> str:
        """
        Determine trend on a single Higher Timeframe using EMA (50/200 or 20/50)
        combined with Swing High/Low structure (HH/HL vs LH/LL).
        """
        if not candles or len(candles) < 10:
            return "SIDEWAY"

        closes = np.array([float(c["close"]) for c in candles], dtype=float)
        highs = np.array([float(c["high"]) for c in candles], dtype=float)
        lows = np.array([float(c["low"]) for c in candles], dtype=float)

        # 1. EMA Trend
        fast_p = 50 if len(closes) >= 60 else min(20, max(5, len(closes) // 3))
        slow_p = 200 if len(closes) >= 210 else min(50, max(10, len(closes) // 2))
        ema_fast = self._calc_ema(closes, fast_p)
        ema_slow = self._calc_ema(closes, slow_p)

        cur_close = closes[-1]
        ef_now = ema_fast[-1]
        es_now = ema_slow[-1]
        ef_slope = ef_now - ema_fast[max(0, len(ema_fast) - 4)]

        if cur_close > ef_now and ef_now > es_now:
            ema_trend = "BULLISH"
        elif cur_close < ef_now and ef_now < es_now:
            ema_trend = "BEARISH"
        elif cur_close > ef_now and ef_slope > 0:
            ema_trend = "BULLISH"
        elif cur_close < ef_now and ef_slope < 0:
            ema_trend = "BEARISH"
        else:
            ema_trend = "SIDEWAY"

        # 2. Swing Structure (HH/HL vs LH/LL)
        w = 2 if len(candles) < 30 else 3
        swing_highs: List[float] = []
        swing_lows: List[float] = []
        for i in range(w, len(candles) - w):
            if highs[i] == np.max(highs[i - w : i + w + 1]):
                swing_highs.append(float(highs[i]))
            if lows[i] == np.min(lows[i - w : i + w + 1]):
                swing_lows.append(float(lows[i]))

        struct_trend = "SIDEWAY"
        if len(swing_highs) >= 2 and len(swing_lows) >= 2:
            hh = swing_highs[-1] > swing_highs[-2]
            hl = swing_lows[-1] > swing_lows[-2]
            lh = swing_highs[-1] < swing_highs[-2]
            ll = swing_lows[-1] < swing_lows[-2]
            if hh and hl:
                struct_trend = "BULLISH"
            elif lh and ll:
                struct_trend = "BEARISH"

        if ema_trend == struct_trend:
            return ema_trend
        if struct_trend == "SIDEWAY":
            return ema_trend
        if ema_trend == "SIDEWAY":
            return struct_trend
        return "SIDEWAY"

    def analyze_htf_context(
        self,
        mid_candles: Optional[List[Dict[str, Any]]],
        macro_candles: Optional[List[Dict[str, Any]]],
        mid_tf: str,
        macro_tf: str,
        current_price: float,
        symbol: str = "UNKNOWN",
    ) -> HTFContext:
        """
        Build multi-timeframe Higher Timeframe context:
        - Mid & Macro trends (EMA + Swing Structure)
        - Range Position (Deep Discount < 30%, Discount < 40%, Equilibrium 40-60%, Premium > 60%)
        - Nearest HTF Supply/Demand reference levels
        """
        mid_trend = self._classify_single_tf_trend(mid_candles or [])
        macro_trend = self._classify_single_tf_trend(macro_candles or []) if macro_candles else mid_trend

        if macro_trend == mid_trend:
            overall = macro_trend
        elif macro_trend == "BULLISH" and mid_trend == "SIDEWAY":
            overall = "BULLISH"
        elif macro_trend == "BEARISH" and mid_trend == "SIDEWAY":
            overall = "BEARISH"
        elif macro_trend == "SIDEWAY":
            overall = mid_trend
        else:
            overall = "SIDEWAY"

        ref_candles = macro_candles if (macro_candles and len(macro_candles) >= 10) else (mid_candles or [])
        range_low = min(float(c["low"]) for c in ref_candles) if ref_candles else current_price
        range_high = max(float(c["high"]) for c in ref_candles) if ref_candles else current_price
        span = max(range_high - range_low, 1e-8)
        pos_pct = max(0.0, min(100.0, ((current_price - range_low) / span) * 100.0))

        if pos_pct < 30.0:
            price_zone = "DEEP_DISCOUNT"
        elif pos_pct < 40.0:
            price_zone = "DISCOUNT"
        elif pos_pct <= 60.0:
            price_zone = "EQUILIBRIUM"
        else:
            price_zone = "PREMIUM"

        # Optional HTF Supply/Demand proximal references
        htf_supply_prox = None
        htf_demand_prox = None
        if ref_candles and len(ref_candles) >= 20:
            htf_zones = self.detect_zones(ref_candles, symbol=symbol, timeframe=macro_tf)
            above_supplies = [z for z in htf_zones if z.zone_type == ZoneType.SUPPLY and z.proximal > current_price * 1.01]
            below_demands = [z for z in htf_zones if z.zone_type == ZoneType.DEMAND and z.proximal < current_price * 0.99]
            if above_supplies:
                htf_supply_prox = min(above_supplies, key=lambda z: z.proximal).proximal
            if below_demands:
                htf_demand_prox = max(below_demands, key=lambda z: z.proximal).proximal

        return HTFContext(
            mid_timeframe=mid_tf,
            macro_timeframe=macro_tf,
            mid_trend=mid_trend,
            macro_trend=macro_trend,
            overall_trend=overall,
            range_position_pct=round(pos_pct, 1),
            price_zone=price_zone,
            range_low=range_low,
            range_high=range_high,
            htf_supply_proximal=htf_supply_prox,
            htf_demand_proximal=htf_demand_prox,
        )

    def analyze_mtf(
        self,
        candles: List[Dict[str, Any]],
        symbol: str,
        timeframe: str = "1h",
        htf_context: Optional[HTFContext] = None,
        macro_bias: str = "BULLISH",
        has_open_long: bool = False,
        open_long_avg_entry: float = 0.0,
        min_rr_ratio: float = 2.0,
    ) -> SDSignal:
        """
        Pure Supply & Demand multi-timeframe decision engine with configurable Macro Bias.
        - ONLY buys at valid Demand Zones; ONLY sells/takes profit at valid Supply Zones.
        - When `macro_bias == "BULLISH"` (low-price long-term bullish thesis):
          * Prioritizes buying at Demand in Discount/Deep Discount with extended TP (R:R >= 1:3 or HTF Supply).
          * At Supply in Discount (< 40%), takes only 50% partial profit (if in profit) to hold core for long-term upside;
            never panic-sells at a loss in Discount.
          * Takes 100% profit at Supply in Premium (> 60%) or when HTF turns BEARISH.
        """
        base_sig = self.analyze(candles, symbol=symbol, timeframe=timeframe)
        base_sig.htf_context = htf_context

        if not candles or len(candles) < 20:
            return base_sig

        bias = (macro_bias or "BULLISH").upper().strip()
        htf_trend = htf_context.overall_trend if htf_context else "SIDEWAY"
        price_zone = htf_context.price_zone if htf_context else "DISCOUNT"
        pos_pct = htf_context.range_position_pct if htf_context else 35.0
        current_price = base_sig.current_price

        atr_list = self.calculate_atr(candles)
        curr_atr = atr_list[-1] if atr_list else (current_price * 0.01)

        # ---- CASE 1: BUY AT DEMAND ZONE ----
        if base_sig.action == "BUY" and base_sig.nearest_demand:
            zone = base_sig.nearest_demand
            allow_buy = False
            filter_note = ""

            if bias == "BULLISH":
                if htf_trend in ["BULLISH", "SIDEWAY"]:
                    allow_buy = True
                    filter_note = f"HTF {htf_trend} | Vùng giá {price_zone} ({pos_pct:.0f}%) — Ưu tiên mua gom theo xu hướng dài hạn"
                elif htf_trend == "BEARISH" and price_zone in ["DEEP_DISCOUNT", "DISCOUNT"] and zone.status == ZoneStatus.FRESH and zone.score >= 75.0:
                    allow_buy = True
                    filter_note = f"HTF hồi giảm nhưng giá ở vùng thấp {price_zone} ({pos_pct:.0f}%) + Demand FRESH (Điểm {zone.score:.0f})"
                else:
                    filter_note = f"Bỏ qua BUY: HTF đang BEARISH và vùng Demand chưa đủ điều kiện gom sâu ({price_zone}, {zone.status.value})"
            elif bias == "NEUTRAL":
                if htf_trend in ["BULLISH", "SIDEWAY"]:
                    allow_buy = True
                    filter_note = f"HTF {htf_trend} ({price_zone} {pos_pct:.0f}%)"
                else:
                    filter_note = "Bỏ qua BUY: HTF đang BEARISH (chế độ trung lập)"
            else:  # BEARISH bias
                if htf_trend == "BULLISH" or (price_zone == "DEEP_DISCOUNT" and zone.status == ZoneStatus.FRESH and zone.score >= 80.0):
                    allow_buy = True
                    filter_note = f"Demand chất lượng cao ({price_zone} {pos_pct:.0f}%)"
                else:
                    filter_note = "Bỏ qua BUY: Macro Bias đang BEARISH"

            if not allow_buy:
                base_sig.action = "HOLD"
                base_sig.reason = filter_note
                return base_sig

            # Compute extended TP when in Discount + BULLISH bias
            entry = current_price
            sl = zone.distal - (self.zone_buffer_atr_mult * curr_atr)
            risk = max(entry - sl, entry * 0.005)
            target_rr = max(min_rr_ratio, 3.0) if (bias == "BULLISH" and price_zone in ["DEEP_DISCOUNT", "DISCOUNT"]) else max(min_rr_ratio, 2.0)

            tp_candidates = [entry + risk * target_rr]
            if htf_context and htf_context.htf_supply_proximal and htf_context.htf_supply_proximal > entry + risk * 1.5:
                tp_candidates.append(htf_context.htf_supply_proximal * 0.998)
            elif base_sig.nearest_supply and base_sig.nearest_supply.proximal > entry + risk * target_rr:
                tp_candidates.append(base_sig.nearest_supply.proximal * 0.998)

            tp = max(tp_candidates) if (bias == "BULLISH" and price_zone in ["DEEP_DISCOUNT", "DISCOUNT"]) else min(tp_candidates)
            rr = round((tp - entry) / risk, 2)

            base_sig.entry_price = round(entry, 6)
            base_sig.stop_loss = round(sl, 6)
            base_sig.take_profit = round(tp, 6)
            base_sig.risk_reward = rr
            base_sig.triggered_zone_id = zone.id
            base_sig.reason = f"{base_sig.reason} | {filter_note} | R:R mục tiêu {rr}:1"
            return base_sig

        # ---- CASE 2: SELL / TAKE PROFIT AT SUPPLY ZONE ----
        if base_sig.action == "SELL" and base_sig.nearest_supply:
            zone = base_sig.nearest_supply
            in_profit = has_open_long and open_long_avg_entry > 0 and (current_price > open_long_avg_entry * 1.005)

            if bias == "BULLISH":
                if price_zone == "PREMIUM" or htf_trend == "BEARISH":
                    base_sig.sell_ratio = 1.0
                    base_sig.triggered_zone_id = zone.id
                    base_sig.reason = (
                        f"{base_sig.reason} | Giá tại vùng cao {price_zone} ({pos_pct:.0f}%) / HTF {htf_trend} → Chốt 100% vị thế"
                    )
                    return base_sig
                elif price_zone in ["DEEP_DISCOUNT", "DISCOUNT"]:
                    if in_profit:
                        base_sig.sell_ratio = 0.5
                        base_sig.triggered_zone_id = zone.id
                        base_sig.reason = (
                            f"{base_sig.reason} | Vùng giá thấp {price_zone} ({pos_pct:.0f}%) + Thiên hướng tăng dài hạn → Chốt 50% bảo vệ lãi, giữ 50% gồng sóng"
                        )
                        return base_sig
                    else:
                        base_sig.action = "HOLD"
                        base_sig.sell_ratio = 0.0
                        base_sig.reason = (
                            f"Giữ vị thế tại Supply khung {timeframe}: Giá đang ở vùng thấp {price_zone} ({pos_pct:.0f}%) "
                            f"và xu hướng dài hạn thiên về tăng (không bán tháo ở vùng thấp)."
                        )
                        return base_sig
                else:  # EQUILIBRIUM
                    if in_profit:
                        base_sig.sell_ratio = 1.0 if (zone.status == ZoneStatus.FRESH and zone.score >= 80.0) else 0.5
                        base_sig.triggered_zone_id = zone.id
                        pct_label = int(base_sig.sell_ratio * 100)
                        base_sig.reason = (
                            f"{base_sig.reason} | Vùng cân bằng ({pos_pct:.0f}%) → Chốt {pct_label}% vị thế đang có lãi"
                        )
                        return base_sig
                    else:
                        base_sig.action = "HOLD"
                        base_sig.sell_ratio = 0.0
                        base_sig.reason = f"Giữ vị thế tại Supply ({price_zone}): Chưa có lãi đủ để chốt từng phần."
                        return base_sig
            else:
                base_sig.sell_ratio = 1.0
                base_sig.triggered_zone_id = zone.id
                return base_sig

        return base_sig
