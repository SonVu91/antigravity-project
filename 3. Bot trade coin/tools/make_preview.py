"""Xuất 3 ảnh mẫu vào logs/preview/ (dữ liệu thật, không gửi Telegram)."""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import load_pairs  # noqa: E402
from src.data.cex_feed import CexFeed  # noqa: E402
from src.data.symbol_resolver import SymbolResolver  # noqa: E402
from src.telegram_ui.lookup_service import LookupService  # noqa: E402
from src.visualizer import chart_renderer as cr  # noqa: E402


async def main():
    out = ROOT / "logs" / "preview"
    out.mkdir(parents=True, exist_ok=True)
    feed = CexFeed(SymbolResolver())
    svc = LookupService(feed, load_pairs())
    try:
        r = await svc.lookup("BTC", "USDT", "1d")
        (out / "btc_1d.png").write_bytes(await cr.render_lookup_chart(r.feed.df, r.analysis))
        r = await svc.lookup("NIGHT", "ADA", "1d")
        (out / "night_ada_1d.png").write_bytes(await cr.render_lookup_chart(r.feed.df, r.analysis))
        m = await svc.mtf("BTC", "USDT")
        (out / "btc_mtf.png").write_bytes(await cr.render_mtf_chart([(x.feed.df, x.analysis) for x in m]))
        print("OK ->", out)
    finally:
        await feed.close()


asyncio.run(main())
