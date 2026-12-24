"""Điểm khởi chạy duy nhất (Bước 1 — SCANNER_ONLY)."""
from __future__ import annotations

import logging
import sys
from datetime import time as dtime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from zoneinfo import ZoneInfo

from telegram import BotCommand
from telegram.ext import Application

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import ROOT_DIR, get_settings, load_pairs  # noqa: E402
from src.data.cex_feed import CexFeed  # noqa: E402
from src.data.symbol_resolver import SymbolResolver  # noqa: E402
from src.telegram_ui.bot_handlers import BotHandlers  # noqa: E402
from src.telegram_ui.lookup_service import LookupService  # noqa: E402

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
log = logging.getLogger("bot")


def setup_logging(level: str = "INFO") -> None:
    log_dir = ROOT_DIR / "logs"
    log_dir.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_h = RotatingFileHandler(log_dir / "bot.log", maxBytes=10 * 1024 * 1024, backupCount=6,
                                 encoding="utf-8")  # bot.log + 6 file xoay = 7 file x 10MB
    file_h.setFormatter(fmt)
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.addHandler(file_h)
    root.addHandler(console)
    for noisy in ("httpx", "httpcore", "apscheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)  # không để lộ token trong URL log


def build_application() -> Application:
    settings = get_settings()
    setup_logging(settings.log_level)
    if not settings.telegram_bot_token:
        raise SystemExit("Thiếu TELEGRAM_BOT_TOKEN trong config/config.env")
    if not settings.allowed_user_id_list:
        raise SystemExit("Thiếu ALLOWED_USER_IDS trong config/config.env (bot khóa mọi người dùng)")
    if settings.run_mode != "SCANNER_ONLY":
        log.warning("RUN_MODE=%s chưa hỗ trợ ở Bước 1, chạy như SCANNER_ONLY", settings.run_mode)

    pairs = load_pairs()
    resolver = SymbolResolver()
    feed = CexFeed(resolver)
    handlers = BotHandlers(settings, pairs, LookupService(feed, pairs))

    async def post_init(app: Application) -> None:
        jq = app.job_queue
        jq.run_daily(handlers.radar_job, time=dtime(7, 30, tzinfo=VN_TZ), name="radar_0730")
        jq.run_daily(handlers.radar_job, time=dtime(20, 0, tzinfo=VN_TZ), name="radar_2000")
        jq.run_repeating(handlers.new_zone_job, interval=600, first=90, name="new_zone_scan")
        try:
            await app.bot.set_my_commands([
                BotCommand("plan", "Quét tức thì Watchlist (Topic 1)"),
                BotCommand("watchlist", "Danh sách cặp theo dõi (Topic 1)"),
                BotCommand("status", "Kiểm tra sức khỏe bot (Topic 2)"),
                BotCommand("help", "Xem bảng lệnh theo Topic"),
            ])
            log.info("Đã cập nhật Menu lệnh Telegram (/plan, /watchlist, /status, /help)")
        except Exception as e:  # noqa: BLE001
            log.warning("Không cập nhật được Menu lệnh Telegram: %s", e)
        try:
            await handlers.post_admin(app.bot, "✅ <b>Bot sẵn sàng</b> · chế độ SCANNER_ONLY\n"
                                               "Radar 07:30 &amp; 20:00 (VN) · gõ /help để xem lệnh.")
        except Exception as e:  # noqa: BLE001
            log.error("Boot ping lỗi (kiểm tra CHAT_ID / TOPIC_ADMIN_ID): %s", e)

    async def post_shutdown(app: Application) -> None:
        log.info("Đang tắt: đóng kết nối CCXT…")
        await feed.close()

    app = (Application.builder().token(settings.telegram_bot_token)
           .post_init(post_init).post_shutdown(post_shutdown).build())
    handlers.register(app)
    return app


def main() -> None:
    app = build_application()
    log.info("Khởi động bot (polling)…")
    app.run_polling(drop_pending_updates=True, allowed_updates=["message", "edited_message", "callback_query"])


if __name__ == "__main__":
    main()
