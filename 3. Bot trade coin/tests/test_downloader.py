"""Unit test offline cho src/data/downloader.py (không gọi mạng thật)."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import pytest

from src.data.cex_feed import OHLCV_COLS, TF_MS, FeedError, FeedResult
from src.data.downloader import (
    HistoricalDownloader,
    load_historical,
    merge_ohlcv,
    parquet_path,
    save_historical,
)

BASE_MS = 1_700_000_000_000  # mốc UTC cố định (ms)


def _make_ohlcv(start_idx: int, count: int, tf: str = "1h", close_offset: float = 0.0) -> pd.DataFrame:
    step = TF_MS[tf]
    rows = []
    for i in range(start_idx, start_idx + count):
        ts = pd.Timestamp(BASE_MS + i * step, unit="ms", tz="UTC")
        base_price = 100.0 + i
        rows.append(
            {
                "ts": ts,
                "open": base_price,
                "high": base_price + 2.0,
                "low": base_price - 1.0,
                "close": base_price + 1.0 + close_offset,
                "volume": 1000.0 + i,
            }
        )
    return pd.DataFrame(rows).set_index("ts")[OHLCV_COLS]


class FakeFeed:
    """Fake CexFeed ghi lại tham số fetch và trả DataFrame lập trình sẵn."""

    def __init__(self, clock_sec: float):
        self._now = clock_sec
        self.calls: List[Dict[str, object]] = []
        self.responses: Dict[Tuple[str, str, str], List[FeedResult | Exception]] = {}

    def _clock(self) -> float:
        return self._now

    def queue(self, base: str, quote: str, tf: str, item: FeedResult | Exception) -> None:
        key = (base.upper(), quote.upper(), tf)
        self.responses.setdefault(key, []).append(item)

    async def fetch(
        self,
        base: str,
        quote: str = "USDT",
        timeframe: str = "1d",
        exchange: Optional[str] = None,
        limit: Optional[int] = None,
        force_synthetic: bool = False,
    ) -> FeedResult:
        self.calls.append(
            {
                "base": base,
                "quote": quote,
                "timeframe": timeframe,
                "exchange": exchange,
                "limit": limit,
                "force_synthetic": force_synthetic,
            }
        )
        key = (base.upper(), quote.upper(), timeframe)
        items = self.responses.get(key)
        if not items:
            raise FeedError(f"Không có dữ liệu fake cho {key}")
        item = items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_parquet_path_and_roundtrip(tmp_path: Path) -> None:
    assert parquet_path(tmp_path, "BTC/USDT", "4h") == tmp_path / "BTC_USDT_4h.parquet"
    assert parquet_path(tmp_path, "night/ada", "1d") == tmp_path / "NIGHT_ADA_1d.parquet"

    assert load_historical(tmp_path, "BTC/USDT", "4h") is None

    df = _make_ohlcv(0, 5, tf="4h")
    # Cố tình đảo thứ tự + chèn bản trùng (keep='last' phải giữ bản sau)
    dup = df.iloc[[1]].copy()
    dup["close"] = 999.0
    messy = pd.concat([df.iloc[[3, 1, 0, 4, 2]], dup])

    path = parquet_path(tmp_path, "BTC/USDT", "4h")
    saved = save_historical(messy, path)
    assert saved == path
    assert path.exists()

    loaded = load_historical(tmp_path, "BTC/USDT", "4h")
    assert loaded is not None
    assert isinstance(loaded.index, pd.DatetimeIndex)
    assert str(loaded.index.tz) == "UTC"
    assert loaded.index.is_monotonic_increasing
    assert not loaded.index.has_duplicates
    assert list(loaded.columns) == OHLCV_COLS
    assert len(loaded) == 5
    assert loaded.loc[df.index[1], "close"] == pytest.approx(999.0)


@pytest.mark.asyncio
async def test_incremental_update_merges_and_drops_unclosed(tmp_path: Path) -> None:
    tf = "1h"
    step = TF_MS[tf]
    # Lần 1: 10 nến đã đóng cửa (idx 0..9), thời điểm hiện tại vừa qua giờ đóng nến 9
    now_run1_ms = BASE_MS + 10 * step + 5_000
    feed = FakeFeed(clock_sec=now_run1_ms / 1000.0)
    df1 = _make_ohlcv(0, 10, tf=tf)
    feed.queue("BTC", "USDT", tf, FeedResult(df1, "binance", "BTC/USDT", tf))

    dl = HistoricalDownloader(feed, data_dir=tmp_path)
    path1 = await dl.download_pair("BTC", "USDT", tf, days=30)
    saved1 = load_historical(tmp_path, "BTC/USDT", tf)
    assert saved1 is not None and len(saved1) == 10
    first_limit = feed.calls[0]["limit"]

    # Lần 2: nến 10, 11, 12 đã đóng cửa; nến 13 CHƯA đóng cửa (mới đi qua 1 nửa nến)
    # 2 nến trùng (8, 9) được cập nhật close_offset=+5.0 + 3 nến mới đã đóng + 1 nến chưa đóng
    now_run2_ms = BASE_MS + 13 * step + step // 2
    feed._now = now_run2_ms / 1000.0
    df2 = _make_ohlcv(8, 6, tf=tf, close_offset=5.0)
    feed.queue("BTC", "USDT", tf, FeedResult(df2, "binance", "BTC/USDT", tf))

    path2 = await dl.download_pair("BTC", "USDT", tf, days=30)
    assert path2 == path1
    second_limit = feed.calls[1]["limit"]
    # Cập nhật tăng dần chỉ tải phần chênh lệch nhỏ, không tải lại toàn bộ 30 ngày
    assert isinstance(second_limit, int) and isinstance(first_limit, int)
    assert second_limit < first_limit
    assert second_limit >= 3

    saved2 = load_historical(tmp_path, "BTC/USDT", tf)
    assert saved2 is not None
    assert len(saved2) == 13
    assert not saved2.index.has_duplicates
    assert saved2.index[-1] == pd.Timestamp(BASE_MS + 12 * step, unit="ms", tz="UTC")
    # Kiểm tra nến trùng idx=9 giữ bản mới nhất (close_offset=+5.0)
    assert saved2.loc[df1.index[9], "close"] == pytest.approx(df1.iloc[9]["close"] + 5.0)


def test_merge_ohlcv_pure() -> None:
    tf = "1h"
    step = TF_MS[tf]
    now_ms = BASE_MS + 12 * step + 1000
    old_df = _make_ohlcv(0, 10, tf=tf)
    new_df = _make_ohlcv(8, 5, tf=tf, close_offset=2.0)  # 8,9 trùng; 10,11 đóng; 12 chưa đóng
    merged = merge_ohlcv(old_df, new_df, tf, now_ms=now_ms)
    assert len(merged) == 12
    assert not merged.index.has_duplicates
    assert merged.iloc[9]["close"] == pytest.approx(old_df.iloc[9]["close"] + 2.0)


@pytest.mark.asyncio
async def test_download_watchlist_synthetic_and_error_isolation(tmp_path: Path) -> None:
    tf = "1d"
    now_ms = BASE_MS + 20 * TF_MS[tf]
    feed = FakeFeed(clock_sec=now_ms / 1000.0)

    feed.queue("BTC", "USDT", tf, FeedResult(_make_ohlcv(0, 5, tf=tf), "binance", "BTC/USDT", tf))
    feed.queue("BAD", "USDT", tf, FeedError("Sàn tạm lỗi"))
    feed.queue(
        "NIGHT",
        "ADA",
        tf,
        FeedResult(_make_ohlcv(0, 5, tf=tf), "binance+mexc", "NIGHT/ADA", tf, synthetic=True),
    )

    pairs_cfg = {
        "watchlist": {
            "BTC/USDT": {"risk_pct": 1.0},
            "BAD/USDT": {"risk_pct": 0.5},
            "NIGHT/ADA": {"synthetic": True, "base": "NIGHT/USDT", "quote": "ADA/USDT"},
        }
    }

    dl = HistoricalDownloader(feed, data_dir=tmp_path)
    saved = await dl.download_watchlist(pairs_cfg, days=30, timeframes=[tf])

    assert ("BTC/USDT", tf) in saved
    assert ("NIGHT/ADA", tf) in saved
    assert ("BAD/USDT", tf) not in saved
    assert saved[("BTC/USDT", tf)].exists()
    assert saved[("NIGHT/ADA", tf)].exists()

    calls_by_sym = {(c["base"], c["quote"]): c for c in feed.calls}
    assert calls_by_sym[("BTC", "USDT")]["force_synthetic"] is False
    assert calls_by_sym[("NIGHT", "ADA")]["force_synthetic"] is True
