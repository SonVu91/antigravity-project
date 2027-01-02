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
    cap_default = fm.lookup_caption(an, "binance")
    assert len(cap_default) <= 950
    assert "SCANNER_ONLY · không phải lời khuyên đầu tư" in cap_default
    cap_paper = fm.lookup_caption(an, "binance", run_mode="PAPER")
    assert "PAPER · không phải lời khuyên đầu tư" in cap_paper
    assert "SCANNER_ONLY" not in cap_paper
    long_lines = ["x" * 400] * 5
    assert len(fm.fit_caption(long_lines)) <= 950
    assert len(fm.mtf_callback("NIGHT", "ADA", "mexc").encode()) <= 64
    for cmd in ("?btc,d1", "?night,ada,mtf", "/plan", "/watchlist", "/status"):
        assert cmd.replace("&", "&amp;") in fm.help_text() or cmd in fm.help_text()


def test_zone_distance_sign_and_smart_price_format():
    from src.core.analysis import zone_distance_pct
    d_below = Zone("demand", "1d", 90.0, 85.0, 0, 0, 1, score=80, grade="S")
    s_above = Zone("supply", "1d", 110.0, 115.0, 0, 0, 1, score=80, grade="S")
    assert zone_distance_pct(d_below, 100.0) == pytest.approx(-10.0)
    assert zone_distance_pct(s_above, 100.0) == pytest.approx(10.0)
    assert "(-10.0%)" in fm._zone_line(d_below, 100.0)
    assert "(+10.0%)" in fm._zone_line(s_above, 100.0)
    assert fm.fmt_price(68420.55) == "68,420.6"
    assert fm.fmt_price(0.38451) == "0.3845"
    assert fm.fmt_price(0.045123) == "0.04512"


def test_format_plan_help_and_ratio_caption():
    from src.core.models import Signal
    sd_sig = Signal("BTC/USDT", "4h", "SD", "long", 100.0, 95.0, 110.0, 120.0,
                    net_rr=3.5, blended_rr=2.5, tp2_rr=3.5, grade="S", score=88,
                    grade_label="Hạng S (88đ)", mode="ZONE", tp_mode="SPLIT_TP",
                    quality_multiplier=0.75, is_counter_trend=True, expected_profit_pct=20.0)
    box_sig = Signal("ADA/USDT", "4h", "RANGE", "long", 0.4, 0.36, None, 0.5,
                     net_rr=2.4, blended_rr=2.4, tp2_rr=2.4,
                     grade_label="Box Vòng 1/3", mode="BOX_LIMIT", tp_mode="SINGLE_TP",
                     quality_multiplier=1.0, is_counter_trend=False, expected_profit_pct=25.0)
    plan = fm.radar_text("🎯 /plan", [("BTC/USDT", "4h", sd_sig), ("ADA/USDT", "4h", box_sig)])
    assert "Blended R:R 2.5 | TP2 R:R 3.5" in plan
    assert "Chất lượng 0.75x" in plan and "Ngược HTF" in plan
    assert "TP1" not in fm.signal_line(box_sig) and "TP 0.5000" in fm.signal_line(box_sig)
    assert "Box Vòng 1/3" in plan and "Chất lượng 1.0x" in plan

    ht = fm.help_text()
    assert "Topic 1" in ht and "Topic 2" in ht and "Bước 3" in ht

    an_cross = Analysis("NIGHT/ADA", "1d", 0.12, "sideway", [],
                        ratio_metrics={"value": 0.12, "sma20": 0.15, "zscore": -1.8, "rsi14": 31.0})
    cap = fm.lookup_caption(an_cross, "mexc", synthetic=True)
    assert "Tỷ giá:" in cap and "Z=-1.80" in cap and "Vùng tích lũy rẻ" in cap and len(cap) <= 950


def test_resample_ohlcv_1w_monday_utc():
    # Bắt đầu từ Thứ Tư 2025-01-01 00:00 UTC -> trải qua các tuần mở cửa 2024-12-30, 2025-01-06, 2025-01-13, 2025-01-20
    df = _df(24 * 20, start="2025-01-01 00:00", freq="1h")
    now_ms = pd.Timestamp("2025-01-20 12:00", tz="UTC").timestamp() * 1000
    out = cf.resample_ohlcv(df, "1w", now_ms=now_ms)
    assert len(out) == 3
    assert list(out.index) == [
        pd.Timestamp("2024-12-30 00:00", tz="UTC"),
        pd.Timestamp("2025-01-06 00:00", tz="UTC"),
        pd.Timestamp("2025-01-13 00:00", tz="UTC"),
    ]
    assert (out.index.weekday == 0).all()
    assert (out.index.hour == 0).all() and (out.index.minute == 0).all()


def test_cex_feed_evict_cleans_locks():
    now = [1000.0]
    feed = cf.CexFeed(resolver=SymbolResolver(), clock=lambda: now[0])
    dummy = cf.FeedResult(_df(2), "binance", "BTC/USDT", "1h")
    k_free = ("BTC", "USDT", "1h", "", None, False)
    k_busy = ("ETH", "USDT", "1h", "", None, False)
    k_fresh = ("ADA", "USDT", "1h", "", None, False)

    async def go():
        feed._cache[k_free] = (0.0, dummy)
        feed._locks[k_free] = asyncio.Lock()
        feed._cache[k_busy] = (0.0, dummy)
        busy_lock = asyncio.Lock()
        await busy_lock.acquire()
        feed._locks[k_busy] = busy_lock
        feed._cache[k_fresh] = (950.0, dummy)
        feed._locks[k_fresh] = asyncio.Lock()

        feed._evict()

        assert k_free not in feed._cache and k_free not in feed._locks
        assert k_busy not in feed._cache and k_busy in feed._locks
        assert k_fresh in feed._cache and k_fresh in feed._locks
        busy_lock.release()

    asyncio.run(go())


def test_rss_mb_positive_float():
    from src.telegram_ui.bot_handlers import rss_mb
    ram = rss_mb()
    assert isinstance(ram, float) and ram > 0


def test_wrong_topic_hint_and_silent_blocks():
    from types import SimpleNamespace
    from src.telegram_ui.bot_handlers import BotHandlers

    class FakeMsg:
        def __init__(self, thread_id):
            self.message_thread_id = thread_id
            self.sender_chat = None
            self.text = ""
            self.caption = ""
            self.replies = []

        async def reply_text(self, text, **kw):
            self.replies.append(text)

    class FakeQuery:
        def __init__(self):
            self.answers = []
            self.data = "mtf:BTC:USDT:"

        async def answer(self, text=None, show_alert=False):
            self.answers.append((text, show_alert))

    def make_update(user_id, chat_id, thread_id, callback_query=None):
        return SimpleNamespace(
            effective_user=SimpleNamespace(id=user_id),
            effective_chat=SimpleNamespace(id=chat_id, type="supergroup"),
            effective_message=FakeMsg(thread_id),
            callback_query=callback_query,
        )

    settings = SimpleNamespace(
        allowed_user_id_list=[111],
        telegram_chat_id="-100999",
        telegram_topic_lookup_id=10,
        telegram_topic_admin_id=20,
    )
    h = BotHandlers(settings, {}, None)

    async def go():
        # User hợp lệ gọi /status ở Topic 1 -> nhắc chuyển sang Topic 2
        u1 = make_update(111, -100999, 10)
        await h.cmd_status(u1, None)
        assert u1.effective_message.replies == ["ℹ️ Lệnh quản trị chỉ dùng ở Topic 2 (Quản trị & Lệnh)."]

        # User hợp lệ gọi /plan ở Topic 2 -> nhắc chuyển sang Topic 1
        u2 = make_update(111, -100999, 20)
        await h.cmd_plan(u2, None)
        assert u2.effective_message.replies == ["ℹ️ Lệnh tra cứu/radar chỉ dùng ở Topic 1 (Tra cứu & Radar)."]

        # Callback MTF ở Topic 2 -> q.answer nhắc ngắn
        fq = FakeQuery()
        u_cb = make_update(111, -100999, 20, callback_query=fq)
        await h.on_mtf_callback(u_cb, None)
        assert fq.answers == [("Dùng ở Topic 1 (Tra cứu & Radar)", False)]

        # User ở Topic General -> chặn im lặng
        u_gen = make_update(111, -100999, None)
        await h.cmd_status(u_gen, None)
        assert u_gen.effective_message.replies == []

        # User không thuộc ALLOWED_USER_IDS -> chặn im lặng
        u_bad = make_update(999, -100999, 10)
        await h.cmd_status(u_bad, None)
        assert u_bad.effective_message.replies == []

    asyncio.run(go())
