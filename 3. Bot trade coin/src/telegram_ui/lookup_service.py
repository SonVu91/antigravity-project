"""Điều phối luồng: cex_feed -> core.analysis -> (chart_renderer). Dùng chung cho handler, Radar, smoke-test."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pandas as pd

from src.core import sd_engine as sd
from src.core.analysis import Analysis, analyze
from src.core.macro_regime import MacroRegimeStatus, evaluate_macro_regime
from src.core.models import Zone
from src.core.range_engine import LOWER_TF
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
        sd_cfg = self.cfg.get("sd", {})
        self.sl_buffer = float(sd_cfg.get("sl_buffer_atr", sd.DEFAULT_SL_BUFFER_ATR))
        self.default_tp_mode = str(self.cfg.get("default_tp_mode", "SPLIT_TP"))
        self.min_net_rr = float(sd_cfg.get("min_net_rr", sd.MIN_NET_RR))
        self.tier2_enabled = bool(sd_cfg.get("tier2_enabled", False))
        self.tier2_min_score = int(sd_cfg.get("tier2_min_score", 58))
        self.tier2_quality_multiplier = float(sd_cfg.get("tier2_quality_multiplier", 0.35))
        auto_cfg = self.cfg.get("auto_trading", {})
        raw_engines = auto_cfg.get("enabled_engines")
        self.enabled_engines: Optional[Tuple[str, ...]] = tuple(str(e).upper() for e in raw_engines) if raw_engines else None
        raw_tfs = auto_cfg.get("timeframes")
        self.auto_timeframes: Tuple[str, ...] = tuple(str(tf) for tf in raw_tfs) if raw_tfs else ("4h",)
        self.macro_cfg: dict = self.cfg.get("macro_regime", {}) or {}

    def pair_cfg(self, base: str, quote: str) -> dict:
        return self.watchlist.get(f"{base.upper()}/{quote.upper()}", {})

    def proximal_max(self, base: str, quote: str, tf: str) -> Optional[float]:
        return self.pair_cfg(base, quote).get("proximal_max_pct", {}).get(tf)

    async def _htf_context(self, base, quote, tf, exchange, synthetic) -> Tuple[Optional[List[Zone]], Optional[str]]:
        htf = HTF_OF.get(tf)
        if not htf:
            return None, None
        try:
            r = await self.feed.fetch(base, quote, htf, exchange, force_synthetic=synthetic)
            zones = sd.build_zones(r.df, htf)
            trend = str(sd.htf_trend_series(r.df).iloc[-1]) if len(r.df) else None
            return zones, trend
        except Exception as e:  # noqa: BLE001 - HTF chỉ để chấm hợp lưu, không chặn kết quả
            log.info("Bỏ qua hợp lưu HTF %s: %s", htf, e)
            return None, None

    async def _ltf_df(self, base, quote, tf, exchange, synthetic) -> Optional[pd.DataFrame]:
        ltf = LOWER_TF.get(tf)
        if not ltf:
            return None
        try:
            r = await self.feed.fetch(base, quote, ltf, exchange, force_synthetic=synthetic)
            return r.df
        except Exception as e:  # noqa: BLE001 - LTF chỉ dùng xác nhận bổ sung, không chặn lookup chính
            log.info("Bỏ qua dữ liệu LTF %s: %s", ltf, e)
            return None

    async def lookup(self, base: str, quote: str, tf: str, exchange: Optional[str] = None) -> LookupResult:
        tf = normalize_timeframe(tf) or tf
        synthetic = bool(self.pair_cfg(base, quote).get("synthetic"))
        feed_res = await self.feed.fetch(base, quote, tf, exchange, force_synthetic=synthetic)
        htf_zones, htf_trend = await self._htf_context(base, quote, tf, exchange, feed_res.synthetic)
        ltf_df = await self._ltf_df(base, quote, tf, exchange, feed_res.synthetic)
        is_cross = feed_res.synthetic or (base.upper() == "NIGHT" and quote.upper() == "ADA")
        enable_t2 = self.tier2_enabled and tf in self.auto_timeframes
        an = await asyncio.to_thread(
            analyze, feed_res.df, tf, feed_res.symbol, htf_zones, self.sl_buffer,
            htf_trend=htf_trend, is_cross=is_cross, ltf_df=ltf_df,
            default_tp_mode=self.default_tp_mode, min_rr=self.min_net_rr,
            enable_tier2=enable_t2, tier2_min_score=self.tier2_min_score,
            tier2_quality_multiplier=self.tier2_quality_multiplier,
        )
        return LookupResult(feed_res, an)

    async def mtf(self, base: str, quote: str, exchange: Optional[str] = None) -> List[LookupResult]:
        """Phân tích tuần tự 1w -> 1d -> 4h, mỗi khung dùng vùng + xu hướng của khung lớn hơn."""
        synthetic = bool(self.pair_cfg(base, quote).get("synthetic"))
        results: List[LookupResult] = []
        htf_zones: Optional[List[Zone]] = None
        htf_trend: Optional[str] = None
        for tf in MTF_FRAMES:
            fr = await self.feed.fetch(base, quote, tf, exchange, force_synthetic=synthetic)
            ltf_df = await self._ltf_df(base, quote, tf, exchange, fr.synthetic)
            is_cross = fr.synthetic or (base.upper() == "NIGHT" and quote.upper() == "ADA")
            enable_t2 = self.tier2_enabled and tf in self.auto_timeframes
            an = await asyncio.to_thread(
                analyze, fr.df, tf, fr.symbol, htf_zones, self.sl_buffer,
                htf_trend=htf_trend, is_cross=is_cross, ltf_df=ltf_df,
                default_tp_mode=self.default_tp_mode, min_rr=self.min_net_rr,
                enable_tier2=enable_t2, tier2_min_score=self.tier2_min_score,
                tier2_quality_multiplier=self.tier2_quality_multiplier,
            )
            results.append(LookupResult(fr, an))
            htf_zones = an.zones
            htf_trend = an.trend
        return results

    async def macro_regime(self) -> Optional[MacroRegimeStatus]:
        """Đánh giá trạng thái Chu kỳ Vĩ mô 2 Mùa (BULL/BEAR) từ BTC 1D EMA200 (3 ngày)."""
        if not self.macro_cfg.get("enabled", True):
            return None
        anchor = str(self.macro_cfg.get("anchor_symbol", "BTC/USDT"))
        tf = str(self.macro_cfg.get("timeframe", "1d"))
        if "/" not in anchor:
            return None
        base, quote = anchor.split("/", 1)
        try:
            fr = await self.feed.fetch(base, quote, tf)
            return await asyncio.to_thread(evaluate_macro_regime, fr.df, self.macro_cfg)
        except Exception as exc:  # noqa: BLE001 - lỗi lấy BTC 1d không làm hỏng Radar chính
            log.warning("Bỏ qua đánh giá Macro Regime (%s %s): %s", anchor, tf, exc)
            return None
