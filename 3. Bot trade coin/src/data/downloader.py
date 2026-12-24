"""Tải và lưu trữ dữ liệu lịch sử OHLCV dạng Parquet (cập nhật tăng dần cho Backtest)."""
from __future__ import annotations

import argparse
import asyncio
import logging
import math
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from config.settings import ROOT_DIR, load_pairs

from .cex_feed import OHLCV_COLS, TF_MS, CexFeed, drop_unclosed
from .symbol_resolver import SymbolResolver, normalize_timeframe

log = logging.getLogger(__name__)

DEFAULT_DATA_DIR: Path = ROOT_DIR / "data" / "historical"
DEFAULT_TIMEFRAMES: List[str] = ["15m", "1h", "4h", "1d", "1w"]
MS_PER_DAY = 86_400_000
OVERLAP_CANDLES = 3
INITIAL_BUFFER_CANDLES = 20


def parquet_path(data_dir: Path, symbol: str, timeframe: str) -> Path:
    """Trả về đường dẫn chuẩn `<BASE>_<QUOTE>_<timeframe>.parquet` trong `data_dir`."""
    safe_sym = symbol.replace("/", "_").upper()
    return Path(data_dir) / f"{safe_sym}_{timeframe}.parquet"


def _ensure_utc_index(df: pd.DataFrame) -> pd.DataFrame:
    """Đảm bảo index là DatetimeIndex UTC đã loại trùng và sắp xếp tăng dần."""
    out = df.copy()
    if not isinstance(out.index, pd.DatetimeIndex):
        out.index = pd.to_datetime(out.index, utc=True)
    elif out.index.tz is None:
        out.index = out.index.tz_localize("UTC")
    else:
        out.index = out.index.tz_convert("UTC")
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out


def _normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in OHLCV_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"Thiếu cột OHLCV bắt buộc: {missing}")
    out = _ensure_utc_index(df)
    return out[OHLCV_COLS].astype(float)


def load_historical(data_dir: Path, symbol: str, timeframe: str) -> Optional[pd.DataFrame]:
    """Đọc file Parquet lịch sử nếu tồn tại; đảm bảo index UTC tăng dần và đủ 5 cột OHLCV."""
    path = parquet_path(data_dir, symbol, timeframe)
    if not path.exists():
        return None
    df = pd.read_parquet(path, engine="pyarrow")
    if df.empty:
        return _normalize_ohlcv(df) if all(c in df.columns for c in OHLCV_COLS) else None
    return _normalize_ohlcv(df)


def save_historical(df: pd.DataFrame, path: Path) -> Path:
    """Loại trùng index (giữ bản mới nhất), sắp xếp tăng dần và ghi Parquet qua pyarrow."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clean = _normalize_ohlcv(df)
    clean.to_parquet(out_path, engine="pyarrow")
    return out_path


def merge_ohlcv(
    old_df: Optional[pd.DataFrame],
    new_df: pd.DataFrame,
    tf: str,
    now_ms: Optional[float] = None,
) -> pd.DataFrame:
    """Ghép dữ liệu cũ và mới, bỏ trùng timestamp (keep='last'), sort và bỏ nến chưa đóng."""
    norm_tf = normalize_timeframe(tf)
    if norm_tf is None or norm_tf not in TF_MS:
        raise ValueError(f"Khung thời gian '{tf}' không hỗ trợ")

    frames: List[pd.DataFrame] = []
    if old_df is not None and not old_df.empty:
        frames.append(_normalize_ohlcv(old_df))
    if new_df is not None and not new_df.empty:
        frames.append(_normalize_ohlcv(new_df))

    if not frames:
        empty = pd.DataFrame(columns=OHLCV_COLS)
        empty.index = pd.DatetimeIndex([], tz="UTC", name="ts")
        return empty

    merged = pd.concat(frames)
    merged = merged[~merged.index.duplicated(keep="last")].sort_index()
    return drop_unclosed(merged, norm_tf, now_ms)


class HistoricalDownloader:
    """Tải và cập nhật tăng dần lịch sử OHLCV sang định dạng Parquet."""

    def __init__(self, feed: CexFeed, data_dir: Path = DEFAULT_DATA_DIR):
        self.feed = feed
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _now_ms(self) -> float:
        clock = getattr(self.feed, "_clock", None)
        if callable(clock):
            return float(clock()) * 1000.0
        return time.time() * 1000.0

    async def download_pair(
        self,
        base: str,
        quote: str,
        timeframe: str,
        days: int = 365,
        synthetic: bool = False,
        exchange: Optional[str] = None,
    ) -> Path:
        """Tải mới hoặc cập nhật tăng dần 1 cặp/khung và lưu Parquet."""
        tf = normalize_timeframe(timeframe)
        if tf is None or tf not in TF_MS:
            raise ValueError(f"Khung thời gian '{timeframe}' không hỗ trợ")

        base_u = base.strip().upper()
        quote_u = quote.strip().upper()
        symbol = f"{base_u}/{quote_u}"
        path = parquet_path(self.data_dir, symbol, tf)
        old_df = load_historical(self.data_dir, symbol, tf)
        now_ms = self._now_ms()

        if old_df is not None and not old_df.empty:
            last_open_ms = float(
                (old_df.index[-1] - pd.Timestamp("1970-01-01", tz="UTC"))
                // pd.Timedelta(milliseconds=1)
            )
            gap_ms = max(0.0, now_ms - last_open_ms)
            n_candles = max(OVERLAP_CANDLES, math.ceil(gap_ms / TF_MS[tf]) + OVERLAP_CANDLES)
        else:
            n_candles = int(days * MS_PER_DAY // TF_MS[tf]) + INITIAL_BUFFER_CANDLES

        res = await self.feed.fetch(
            base_u,
            quote_u,
            tf,
            exchange=exchange,
            limit=n_candles,
            force_synthetic=synthetic,
        )
        merged = merge_ohlcv(old_df, res.df, tf, now_ms=self._now_ms())
        return save_historical(merged, path)

    async def download_watchlist(
        self,
        pairs_cfg: dict,
        days: int = 365,
        timeframes: Optional[List[str]] = None,
        exchange: Optional[str] = None,
    ) -> Dict[Tuple[str, str], Path]:
        """Duyệt toàn bộ watchlist và các khung thời gian; lỗi 1 cặp không làm sập đợt tải."""
        watchlist = pairs_cfg.get("watchlist", {}) or {}
        tfs = list(timeframes) if timeframes else list(DEFAULT_TIMEFRAMES)
        saved: Dict[Tuple[str, str], Path] = {}

        for symbol, meta in watchlist.items():
            if "/" not in symbol:
                log.warning("Bỏ qua symbol không hợp lệ: %s", symbol)
                continue
            base, quote = symbol.split("/", 1)
            is_synthetic = bool((meta or {}).get("synthetic", False))
            for tf in tfs:
                try:
                    path = await self.download_pair(
                        base=base,
                        quote=quote,
                        timeframe=tf,
                        days=days,
                        synthetic=is_synthetic,
                        exchange=exchange,
                    )
                    saved[(symbol.upper(), normalize_timeframe(tf) or tf)] = path
                except Exception as exc:  # noqa: BLE001 - không làm sập cả đợt tải
                    log.warning("Tải %s %s thất bại: %s", symbol, tf, exc)
        return saved


async def _run_cli(args: argparse.Namespace) -> None:
    pairs_cfg = load_pairs()
    if args.symbols:
        wanted = {s.strip().upper() for s in args.symbols.split(",") if s.strip()}
        watchlist = pairs_cfg.get("watchlist", {}) or {}
        filtered = {k: v for k, v in watchlist.items() if k.upper() in wanted}
        for sym in wanted:
            if sym not in {k.upper() for k in filtered}:
                filtered[sym] = {}
        pairs_cfg = {**pairs_cfg, "watchlist": filtered}

    timeframes = [t.strip() for t in args.timeframes.split(",") if t.strip()]
    resolver = SymbolResolver()
    feed = CexFeed(resolver)
    downloader = HistoricalDownloader(feed, data_dir=DEFAULT_DATA_DIR)
    try:
        saved = await downloader.download_watchlist(
            pairs_cfg,
            days=args.days,
            timeframes=timeframes,
            exchange=args.exchange,
        )
        print(f"Đã lưu {len(saved)} file Parquet tại {DEFAULT_DATA_DIR}:")
        for (symbol, tf), path in saved.items():
            df = load_historical(DEFAULT_DATA_DIR, symbol, tf)
            if df is None or df.empty:
                print(f"  - {symbol} [{tf}]: 0 nến -> {path.name}")
            else:
                start = df.index[0].strftime("%Y-%m-%d %H:%M")
                end = df.index[-1].strftime("%Y-%m-%d %H:%M")
                print(f"  - {symbol} [{tf}]: {len(df)} nến ({start} -> {end} UTC) -> {path.name}")
    finally:
        await feed.close()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Tải dữ liệu lịch sử OHLCV dạng Parquet phục vụ Backtest"
    )
    parser.add_argument("--days", type=int, default=365, help="Số ngày lịch sử cần tải (mặc định: 365)")
    parser.add_argument(
        "--symbols",
        type=str,
        default=None,
        help="Danh sách cặp phân tách bằng dấu phẩy (vd: BTC/USDT,NIGHT/ADA)",
    )
    parser.add_argument(
        "--timeframes",
        type=str,
        default=",".join(DEFAULT_TIMEFRAMES),
        help="Danh sách khung phân tách bằng dấu phẩy (mặc định: 15m,1h,4h,1d,1w)",
    )
    parser.add_argument("--exchange", type=str, default=None, help="Ép sàn cố định (tùy chọn)")
    return parser


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    asyncio.run(_run_cli(_build_parser().parse_args()))
