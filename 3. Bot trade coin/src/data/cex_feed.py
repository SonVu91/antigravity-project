"""Lấy OHLCV từ CEX qua ccxt.async_support; TTL cache; Synthetic Cross (NIGHT/ADA)."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

import pandas as pd

from .symbol_resolver import SymbolNotFound, SymbolResolver, normalize_timeframe

log = logging.getLogger(__name__)

TF_MS = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000,
         "1d": 86_400_000, "1w": 604_800_000}
CACHE_TTL = {"5m": 30, "15m": 60, "1h": 120, "4h": 300, "1d": 600, "1w": 1800}
# Nến phụ để resample khi dựng cặp chéo (theo đặc tả v4.4)
RESAMPLE_FROM = {"1h": "5m", "4h": "15m", "1d": "1h", "1w": "1h"}
NATIVE_LIMIT = 500
SYNTH_LIMIT = {"1h": 300, "4h": 300, "1d": 250, "1w": 60}
_RULE = {"1h": "1h", "4h": "4h", "1d": "1D", "1w": "7D"}
OHLCV_COLS = ["open", "high", "low", "close", "volume"]


class FeedError(Exception):
    pass


@dataclass
class FeedResult:
    df: pd.DataFrame
    exchange: str            # sàn (cặp chéo: "binance+mexc")
    symbol: str              # "BTC/USDT" hoặc "NIGHT/ADA"
    timeframe: str
    synthetic: bool = False


def _to_df(rows: List[list]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["ts"] + OHLCV_COLS)
    df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    df = df.drop_duplicates("ts").set_index("ts").sort_index().astype(float)
    return df


def drop_unclosed(df: pd.DataFrame, tf: str, now_ms: Optional[float] = None) -> pd.DataFrame:
    """Chỉ giữ nến đã đóng cửa."""
    if df.empty:
        return df
    now_ms = now_ms if now_ms is not None else time.time() * 1000
    open_ms = (df.index - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta(milliseconds=1)
    return df[(open_ms + TF_MS[tf]) <= now_ms]


def resample_ohlcv(df: pd.DataFrame, tf: str, now_ms: Optional[float] = None) -> pd.DataFrame:
    """Gộp nến nhỏ -> nến `tf`; bỏ nến cuối chưa đủ chu kỳ."""
    rule = _RULE[tf]
    kw = {"label": "left", "closed": "left"}
    if tf == "1w":
        # 1970-01-05 là Thứ Hai 00:00 UTC (chuẩn nến tuần CEX/TradingView)
        kw["origin"] = pd.Timestamp("1970-01-05", tz="UTC")
    agg = df.resample(rule, **kw).agg({"open": "first", "high": "max", "low": "min",
                                       "close": "last", "volume": "sum"}).dropna(subset=["open", "close"])
    return drop_unclosed(agg, tf, now_ms)


def build_cross(base_df: pd.DataFrame, quote_df: pd.DataFrame) -> pd.DataFrame:
    """R = Price(BASE/USDT)/Price(QUOTE/USDT) (inner join theo timestamp).
    QuoteVol = min(Vol_B*Close_B, Vol_Q*Close_Q)."""
    j = base_df.join(quote_df, how="inner", lsuffix="_b", rsuffix="_q")
    out = pd.DataFrame(index=j.index)
    for k in ("open", "high", "low", "close"):
        out[k] = j[f"{k}_b"] / j[f"{k}_q"]
    out["high"] = out[["open", "high", "low", "close"]].max(axis=1)
    out["low"] = out[["open", "high", "low", "close"]].min(axis=1)
    out["volume"] = pd.concat([j["volume_b"] * j["close_b"], j["volume_q"] * j["close_q"]], axis=1).min(axis=1)
    return out.replace([float("inf"), float("-inf")], float("nan")).dropna()


class CexFeed:
    def __init__(self, resolver: SymbolResolver, clock: Callable[[], float] = time.time):
        self.resolver = resolver
        self._clock = clock
        self._cache: Dict[tuple, Tuple[float, FeedResult]] = {}
        self._locks: Dict[tuple, asyncio.Lock] = {}

    # ---------------------------------------------------------------- raw fetch
    async def _fetch_raw(self, exch: str, symbol: str, tf: str, limit: int) -> pd.DataFrame:
        if limit > 1000:
            return await self._fetch_range(exch, symbol, tf, limit)
        ex = self.resolver.get_exchange(exch)
        await self.resolver.ensure_markets(exch)
        rows = await ex.fetch_ohlcv(symbol, tf, limit=limit)
        if not rows:
            raise FeedError(f"{exch} {symbol} {tf}: không có dữ liệu")
        return _to_df(rows)

    async def _fetch_range(self, exch: str, symbol: str, tf: str, n_candles: int) -> pd.DataFrame:
        """Lấy ~n_candles nến `tf` tính từ hiện tại (phân trang theo `since`)."""
        ex = self.resolver.get_exchange(exch)
        await self.resolver.ensure_markets(exch)
        since = int(self._clock() * 1000) - n_candles * TF_MS[tf]
        rows: List[list] = []
        for _ in range(80):
            batch = await ex.fetch_ohlcv(symbol, tf, since=since, limit=1000)
            if not batch:
                break
            rows += batch
            nxt = batch[-1][0] + 1
            if nxt <= since or batch[-1][0] + TF_MS[tf] >= self._clock() * 1000:
                break
            since = nxt
        if not rows:
            raise FeedError(f"{exch} {symbol} {tf}: không có dữ liệu")
        return _to_df(rows)

    async def _leg(self, coin: str, exchange: Optional[str]) -> List[Tuple[str, str]]:
        return await self.resolver.resolve(coin, "USDT", exchange)

    # ---------------------------------------------------------------- public API
    async def fetch(self, base: str, quote: str = "USDT", timeframe: str = "1d",
                    exchange: Optional[str] = None, limit: Optional[int] = None,
                    force_synthetic: bool = False) -> FeedResult:
        tf = normalize_timeframe(timeframe)
        if tf is None or tf not in TF_MS:
            raise FeedError(f"Khung '{timeframe}' không hỗ trợ")
        base, quote = base.upper(), (quote or "USDT").upper()
        key = (base, quote, tf, (exchange or "").lower(), limit, force_synthetic)
        hit = self._cache.get(key)
        if hit and self._clock() - hit[0] < CACHE_TTL[tf]:
            return hit[1]
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            hit = self._cache.get(key)
            if hit and self._clock() - hit[0] < CACHE_TTL[tf]:
                return hit[1]
            res = await self._fetch_uncached(base, quote, tf, exchange, limit, force_synthetic)
            self._cache[key] = (self._clock(), res)
            self._evict()
            return res

    def _evict(self) -> None:
        now = self._clock()
        for k in [k for k, (t, r) in self._cache.items() if now - t > CACHE_TTL[k[2]] * 3]:
            self._cache.pop(k, None)
            lock = self._locks.get(k)
            if lock is not None and not lock.locked():
                self._locks.pop(k, None)

    async def _fetch_uncached(self, base, quote, tf, exchange, limit, force_synthetic) -> FeedResult:
        now_ms = self._clock() * 1000
        if not force_synthetic:
            cands = await self.resolver.candidates(base, quote, exchange)
            last_err: Optional[Exception] = None
            for exch, symbol in cands:
                try:
                    df = await self._fetch_raw(exch, symbol, tf, limit or NATIVE_LIMIT)
                    return FeedResult(drop_unclosed(df, tf, now_ms), exch, symbol, tf)
                except Exception as e:  # noqa: BLE001 - thử sàn kế tiếp
                    log.warning("fetch %s %s %s lỗi: %s", exch, symbol, tf, e)
                    last_err = e
            if cands and last_err is not None:
                raise FeedError(f"Không lấy được nến {base}/{quote} {tf}: {last_err}")
            if quote == "USDT":
                raise SymbolNotFound(f"{base}/{quote}", await self.resolver.suggest(base))
        return await self._synthetic(base, quote, tf, exchange, limit, now_ms)

    async def _synthetic(self, base, quote, tf, exchange, limit, now_ms) -> FeedResult:
        legs_b, legs_q = await asyncio.gather(self._leg(base, exchange), self._leg(quote, exchange))
        eb, sb = legs_b[0]
        eq, sq = legs_q[0]
        aux = RESAMPLE_FROM.get(tf, tf) if tf in RESAMPLE_FROM else tf
        n_target = limit or SYNTH_LIMIT.get(tf, NATIVE_LIMIT)
        n_aux = n_target * (TF_MS[tf] // TF_MS[aux])
        df_b, df_q = await asyncio.gather(self._fetch_range(eb, sb, aux, n_aux),
                                          self._fetch_range(eq, sq, aux, n_aux))
        cross = build_cross(drop_unclosed(df_b, aux, now_ms), drop_unclosed(df_q, aux, now_ms))
        if aux != tf:
            cross = resample_ohlcv(cross, tf, now_ms)
        if cross.empty:
            raise FeedError(f"Cặp chéo {base}/{quote}: không có timestamp chung")
        return FeedResult(cross, eb if eb == eq else f"{eb}+{eq}", f"{base}/{quote}", tf, synthetic=True)

    async def fetch_ticker_price(
        self,
        base: str,
        quote: str = "USDT",
        exchange: Optional[str] = None,
    ) -> float:
        """Lấy giá ticker realtime (ưu tiên last -> close -> trung bình bid/ask).
        Tuyệt đối không dùng ticker high/low 24h để tránh quét nhầm SL/TP."""
        base, quote = base.upper(), (quote or "USDT").upper()
        cands = await self.resolver.candidates(base, quote, exchange)
        last_err: Optional[Exception] = None
        for exch, symbol in cands:
            try:
                ex = self.resolver.get_exchange(exch)
                ticker = await ex.fetch_ticker(symbol)
                if isinstance(ticker, dict):
                    price = ticker.get("last")
                    if price is None or float(price) <= 0:
                        price = ticker.get("close")
                    if price is None or float(price) <= 0:
                        bid = ticker.get("bid")
                        ask = ticker.get("ask")
                        if bid is not None and ask is not None and float(bid) > 0 and float(ask) > 0:
                            price = (float(bid) + float(ask)) / 2.0
                    if price is not None and float(price) > 0:
                        return float(price)
                last_err = FeedError(f"{exch} {symbol}: ticker không có giá hợp lệ")
            except Exception as e:  # noqa: BLE001 - thử sàn kế tiếp
                log.warning("fetch_ticker %s %s lỗi: %s", exch, symbol, e)
                last_err = e
        raise FeedError(f"Không lấy được giá ticker {base}/{quote}: {last_err}")

    async def fetch_funding_rate_24h_pct(
        self,
        base: str,
        quote: str = "USDT",
        exchange: Optional[str] = None,
    ) -> float:
        """Lấy funding rate perpetual swap (kỳ 8h) và quy đổi sang %/24h. Fail-open về 0.0."""
        base, quote = base.upper(), (quote or "USDT").upper()
        swap_sym = f"{base}/{quote}:{quote}"
        exchanges = [exchange.lower()] if exchange else ("binance", "okx", "bybit")
        for exch in exchanges:
            try:
                ex = self.resolver.get_exchange(exch)
                if not hasattr(ex, "fetch_funding_rate"):
                    continue
                res = await ex.fetch_funding_rate(swap_sym)
                if isinstance(res, dict) and res.get("fundingRate") is not None:
                    return float(res["fundingRate"]) * 3.0 * 100.0
            except Exception as e:  # noqa: BLE001 - fail-open
                log.debug("fetch_funding_rate %s %s lỗi: %s", exch, swap_sym, e)
        return 0.0

    async def close(self) -> None:
        """Đóng sạch toàn bộ session CCXT."""
        self._cache.clear()
        await self.resolver.close()
