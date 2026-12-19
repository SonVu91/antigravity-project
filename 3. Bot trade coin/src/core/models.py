"""Dataclass thuần cho core (không I/O)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Zone:
    kind: str                 # "demand" | "supply"
    timeframe: str
    proximal: float
    distal: float
    start_idx: int            # nến đầu cụm Base
    end_idx: int              # nến cuối cụm Base
    formed_idx: int           # nến cuối Impulse
    atr: float = 0.0
    impulse_ratio: float = 0.0   # tổng thân Impulse / ATR
    touch_count: int = 0
    bos: bool = False
    flip: bool = False
    mtf_overlap: float = 0.0
    score: int = 0
    grade: str = "C"

    @property
    def low(self) -> float:
        return min(self.proximal, self.distal)

    @property
    def high(self) -> float:
        return max(self.proximal, self.distal)

    @property
    def height(self) -> float:
        return self.high - self.low


@dataclass
class RangeBox:
    timeframe: str
    high: float               # Range High (đã Freeze)
    low: float                # Range Low (đã Freeze)
    start_idx: int
    end_idx: int
    atr: float
    width_pct: float
    status: str = "ACTIVE"    # ACTIVE | BROKEN
    cycles: int = 0
    end_ts: Optional[object] = None

    @property
    def height(self) -> float:
        return self.high - self.low


@dataclass
class Signal:
    symbol: str
    timeframe: str
    engine: str               # "SD" | "RANGE"
    side: str                 # "long" | "short"
    entry: float
    sl: float
    tp1: float
    tp2: float
    net_rr: float = 0.0
    blended_rr: float = 0.0
    grade: str = "C"
    score: int = 0
    mode: str = ""            # "ZONE" | "BOX_LIMIT" | "BOX_DEVIATION"
    quality_multiplier: float = 1.0
    project_id: Optional[str] = None
    note: str = field(default="")
