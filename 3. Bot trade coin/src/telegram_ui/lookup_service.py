"""Điều phối luồng: cex_feed -> core.analysis -> (chart_renderer). Dùng chung cho handler, Radar, smoke-test."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pandas as pd

from src.core import sd_engine as sd
from src.core.analysis import Analysis, analyze
from src.core.models import Zone
from src.data.cex_feed import CexFeed, FeedResult
from src.data.symbol_resolver import normalize_timeframe

log = logging.getLogger(__name__)

HTF_OF = {"15m": "1h", "1h": "4h", "4h": "1d", "1d": "1w"}
MTF_FRAMES = ("1w", "1d", "4h")


@dataclass
class LookupResult:
    feed: FeedResult
    analysis: Analysis


class LookupService:
    def __init__(self, feed: CexFeed, pairs_cfg: Optional[dict] = None):
        self.feed = feed
        self.cfg = pairs_cfg or {}
        self.watchlist: Dict[str, dict] = self.cfg.get("watchlist", {})
        self.sl_buffer = float(self.cfg.get("sd", {}).get("sl_buffer_atr", sd.DEFAULT_SL_BUFFER_ATR))

    def pair_cfg(self, base: str, quote: str) -> dict:
        return self.watchlist.get(f"{base.upper()}/{quote.upper()}", {})

    def proximal_max(self, base: str, quote: str, tf: str) -> Optional[float]:
        return self.pair_cfg(base, quote).get("proximal_max_pct", {}).get(tf)

    async def _htf_zones(self, base, quote, tf, exchange, synthetic) -> Optional[List[Zone]]:
        htf = HTF_OF.get(tf)
        if not htf:
            return None
        try:
            r = await self.feed.fetch(base, quote, htf, exchange, force_synthetic=synthetic)
            return sd.build_zones(r.df, htf)
        except Exception as e:  # noqa: BLE001 - HTF chỉ để chấm hợp lưu, không chặn kết quả
            log.info("Bỏ qua hợp lưu HTF %s: %s", htf, e)
            return None

    async def lookup(self, base: str, quote: str, tf: str, exchange: Optional[str] = None) -> LookupResult:
        tf = normalize_timeframe(tf) or tf
        synthetic = bool(self.pair_cfg(base, quote).get("synthetic"))
        feed_res = await self.feed.fetch(base, quote, tf, exchange, force_synthetic=synthetic)
        htf_zones = await self._htf_zones(base, quote, tf, exchange, feed_res.synthetic)
        an = await asyncio.to_thread(analyze, feed_res.df, tf, feed_res.symbol, htf_zones, self.sl_buffer)
        return LookupResult(feed_res, an)

    async def mtf(self, base: str, quote: str, exchange: Optional[str] = None) -> List[LookupResult]:
        """Phân tích tuần tự 1w -> 1d -> 4h, mỗi khung dùng vùng của khung lớn hơn để chấm hợp lưu."""
        synthetic = bool(self.pair_cfg(base, quote).get("synthetic"))
        results: List[LookupResult] = []
        htf_zones: Optional[List[Zone]] = None
        for tf in MTF_FRAMES:
            fr = await self.feed.fetch(base, quote, tf, exchange, force_synthetic=synthetic)
            an = await asyncio.to_thread(analyze, fr.df, tf, fr.symbol, htf_zones, self.sl_buffer)
            results.append(LookupResult(fr, an))
            htf_zones = an.zones
        return results
