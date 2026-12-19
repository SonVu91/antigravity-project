import asyncio

import numpy as np
import pandas as pd
import pytest

from src.core.analysis import Analysis
from src.core.models import Zone
from src.data import cex_feed as cf
from src.data.symbol_resolver import SymbolNotFound, SymbolResolver, normalize_timeframe
from src.telegram_ui import formatters as fm


def test_normalize_timeframe():
    assert [normalize_timeframe(x) for x in ("d1", "H4", "W1", "1d", "m15", "h1")] == \
        ["1d", "4h", "1w", "1d", "15m", "1h"]
    assert normalize_timeframe("zz") is None


def _df(n, start="2025-01-01", freq="1h", price=10.0, vol=2.0):
    idx = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    c = price + np.arange(n) * 0.1
    return pd.DataFrame({"open": c - 0.05, "high": c + 0.2, "low": c - 0.2, "close": c, "volume": vol}, index=idx)


def test_cross_inner_join_and_min_quote_volume():
    b = _df(10, price=10.0, vol=5.0)
    q = _df(8, price=2.0, vol=1.0).iloc[2:]  # lệch timestamp -> inner join còn 6 nến
    x = cf.build_cross(b, q)
    assert len(x) == 6 and x.index.equals(q.index)
    assert x["close"].iloc[0] == pytest.approx(b.loc[x.index[0], "close"] / q["close"].iloc[0])
    exp = min(5.0 * b.loc[x.index[0], "close"], 1.0 * q["close"].iloc[0])
    assert x["volume"].iloc[0] == pytest.approx(exp)


def test_resample_ohlcv_4h_and_drop_unclosed():
    df = _df(16, start="2025-01-01 00:00", freq="15min")  # 4 giờ = đúng 1 nến 4h
    out = cf.resample_ohlcv(df, "4h", now_ms=pd.Timestamp("2025-01-02", tz="UTC").timestamp() * 1000)
    assert len(out) == 1
    assert out["open"].iloc[0] == df["open"].iloc[0] and out["close"].iloc[0] == df["close"].iloc[-1]
    assert out["high"].iloc[0] == df["high"].max() and out["volume"].iloc[0] == df["volume"].sum()
    # now giữa nến -> bị loại
    out2 = cf.resample_ohlcv(df, "4h", now_ms=pd.Timestamp("2025-01-01 03:00", tz="UTC").timestamp() * 1000)
    assert out2.empty


class FakeEx:
    def __init__(self, bases):
        self.markets = {f"{b}/USDT": {"base": b, "quote": "USDT", "spot": True, "active": True} for b in bases}
        self.loads = 0
        self.closed = False

    async def load_markets(self, reload=False):
        self.loads += 1
        return self.markets

    async def close(self):
        self.closed = True


def test_resolver_cache_priority_suggest_and_close():
    fakes = {"binance": FakeEx(["BTC", "ADA"]), "okx": FakeEx(["BTC", "KAS"]),
             "bybit": FakeEx([]), "mexc": FakeEx(["NIGHT"])}
    now = [0.0]
    r = SymbolResolver(exchange_factory=lambda n: fakes[n], clock=lambda: now[0])

    async def go():
        c = await r.candidates("btc", "usdt")
        assert c == [("binance", "BTC/USDT"), ("okx", "BTC/USDT")]
        assert await r.candidates("btc", "usdt", "okx") == [("okx", "BTC/USDT")]
        await r.candidates("ada")
        assert fakes["binance"].loads == 1            # cache
        now[0] = 6 * 3600 + 1
        await r.candidates("ada")
        assert fakes["binance"].loads == 2            # hết hạn 6h
        with pytest.raises(SymbolNotFound) as ei:
            await r.resolve("nigth")
        assert "NIGHT" in ei.value.suggestions
        await r.close()
    asyncio.run(go())
    assert all(f.closed for f in fakes.values())


def test_caption_limit_and_callback():
    zones = [Zone("demand", "1d", 100 + i, 90 + i, 0, 0, 1, atr=2.0, score=90, grade="S") for i in range(6)]
    an = Analysis("BTC/USDT", "1d", 105.0, "bullish", zones)
    assert len(fm.lookup_caption(an, "binance")) <= 950
    long_lines = ["x" * 400] * 5
    assert len(fm.fit_caption(long_lines)) <= 950
    assert len(fm.mtf_callback("NIGHT", "ADA", "mexc").encode()) <= 64
    for cmd in ("?btc,d1", "?night,ada,mtf", "/plan", "/watchlist", "/status"):
        assert cmd.replace("&", "&amp;") in fm.help_text() or cmd in fm.help_text()
