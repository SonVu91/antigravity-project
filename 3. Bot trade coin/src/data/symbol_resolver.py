"""Phân giải mã coin -> (sàn, symbol) cho 4 sàn theo thứ tự ưu tiên; cache load_markets() 6 giờ."""
from __future__ import annotations

import asyncio
import difflib
import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

import ccxt.async_support as ccxt_async

log = logging.getLogger(__name__)

EXCHANGE_ORDER: Tuple[str, ...] = ("binance", "okx", "bybit", "mexc")
MARKETS_TTL_SEC = 6 * 3600
SUPPORTED_TIMEFRAMES: Tuple[str, ...] = ("5m", "15m", "1h", "4h", "1d", "1w")

_TF_ALIASES = {
    "5m": "5m", "m5": "5m", "5min": "5m",
    "15m": "15m", "m15": "15m", "15min": "15m",
    "1h": "1h", "h1": "1h", "h": "1h", "60m": "1h",
    "4h": "4h", "h4": "4h", "240m": "4h",
    "1d": "1d", "d1": "1d", "d": "1d", "day": "1d", "daily": "1d",
    "1w": "1w", "w1": "1w", "w": "1w", "week": "1w", "weekly": "1w",
}


def normalize_timeframe(tf: str) -> Optional[str]:
    """`d1`->`1d`, `h4`->`4h`, `W1`->`1w`... Trả None nếu không hỗ trợ."""
    return _TF_ALIASES.get(str(tf).strip().lower())


class SymbolNotFound(Exception):
    def __init__(self, query: str, suggestions: Optional[List[str]] = None):
        self.query = query
        self.suggestions = suggestions or []
        msg = f"Không tìm thấy {query}"
        if self.suggestions:
            msg += ". Ý bạn là: " + ", ".join(self.suggestions) + "?"
        super().__init__(msg)


@dataclass
class _MarketsEntry:
    markets: Dict[str, dict]
    loaded_at: float
    bases: set = field(default_factory=set)


def default_exchange_factory(name: str):
    cls = getattr(ccxt_async, name)
    return cls({
        "enableRateLimit": True,
        "options": {
            "adjustForTimeDifference": True,
            "recvWindow": 10000,
            "defaultType": "spot",
        },
    })


class SymbolResolver:
    def __init__(self, exchange_factory: Callable[[str], object] = default_exchange_factory,
                 ttl: float = MARKETS_TTL_SEC, clock: Callable[[], float] = time.monotonic,
                 order: Tuple[str, ...] = EXCHANGE_ORDER):
        self._factory = exchange_factory
        self._ttl = ttl
        self._clock = clock
        self.order = order
        self._exchanges: Dict[str, object] = {}
        self._markets: Dict[str, _MarketsEntry] = {}
        self._locks: Dict[str, asyncio.Lock] = {}

    # ------------------------------------------------------------ exchanges
    def get_exchange(self, name: str):
        if name not in self._exchanges:
            self._exchanges[name] = self._factory(name)
        return self._exchanges[name]

    async def ensure_markets(self, name: str) -> Optional[Dict[str, dict]]:
        """Trả markets (cache 6h). Sàn lỗi/bị chặn khu vực -> None (bỏ qua, thử sàn kế)."""
        lock = self._locks.setdefault(name, asyncio.Lock())
        async with lock:
            ent = self._markets.get(name)
            if ent and self._clock() - ent.loaded_at < self._ttl:
                return ent.markets
            try:
                ex = self.get_exchange(name)
                markets = await ex.load_markets(True)
            except Exception as e:  # noqa: BLE001
                log.warning("load_markets(%s) lỗi: %s", name, e)
                return ent.markets if ent else None
            bases = {m.get("base") for m in markets.values() if m.get("spot") and m.get("quote") == "USDT"}
            self._markets[name] = _MarketsEntry(markets, self._clock(), bases)
            return markets

    @staticmethod
    def _spot_symbol(markets: Dict[str, dict], base: str, quote: str) -> Optional[str]:
        sym = f"{base}/{quote}"
        m = markets.get(sym)
        if m and m.get("spot") and m.get("active") is not False:
            return sym
        return None

    # ------------------------------------------------------------ resolve
    async def candidates(self, base: str, quote: str = "USDT",
                         exchange: Optional[str] = None) -> List[Tuple[str, str]]:
        """Danh sách (sàn, symbol) có thị trường spot trực tiếp, theo thứ tự ưu tiên (hoặc ép 1 sàn)."""
        base, quote = base.upper(), (quote or "USDT").upper()
        names = [exchange.lower()] if exchange else list(self.order)
        out: List[Tuple[str, str]] = []
        for name in names:
            markets = await self.ensure_markets(name)
            if not markets:
                continue
            sym = self._spot_symbol(markets, base, quote)
            if sym:
                out.append((name, sym))
        return out

    async def suggest(self, base: str, limit: int = 5) -> List[str]:
        pool: set = set()
        for name in self.order:
            ent = self._markets.get(name)
            if ent:
                pool |= ent.bases
        return difflib.get_close_matches(base.upper(), sorted(pool), n=limit, cutoff=0.6)

    async def resolve(self, base: str, quote: str = "USDT", exchange: Optional[str] = None) -> List[Tuple[str, str]]:
        """Như candidates() nhưng ném SymbolNotFound (kèm gợi ý gần đúng) nếu rỗng."""
        if exchange and exchange.lower() not in self.order:
            raise SymbolNotFound(f"sàn '{exchange}' (hỗ trợ: {', '.join(self.order)})")
        cands = await self.candidates(base, quote, exchange)
        if not cands:
            raise SymbolNotFound(f"{base.upper()}/{(quote or 'USDT').upper()}",
                                 await self.suggest(base))
        return cands

    def loaded_exchanges(self) -> List[str]:
        return [n for n in self.order if n in self._markets]

    async def close(self) -> None:
        for name, ex in list(self._exchanges.items()):
            try:
                await ex.close()
            except Exception as e:  # noqa: BLE001
                log.warning("Đóng %s lỗi: %s", name, e)
        self._exchanges.clear()
