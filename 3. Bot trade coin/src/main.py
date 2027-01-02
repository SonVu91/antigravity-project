"""Điểm khởi chạy duy nhất (hỗ trợ SCANNER_ONLY và PAPER)."""
from __future__ import annotations

import logging
import sys
from datetime import time as dtime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Dict, Optional, Set, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import select
from telegram import BotCommand
from telegram.ext import Application, ContextTypes

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import ROOT_DIR, get_settings, load_pairs  # noqa: E402
from src.core.project_manager import ACTIVE_TRADE_STATUSES  # noqa: E402
from src.data.cex_feed import CexFeed  # noqa: E402
from src.data.symbol_resolver import SymbolResolver  # noqa: E402
from src.database.db_session import (  # noqa: E402
    create_async_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from src.database.orm_models import SignalRecord, Trade  # noqa: E402
from src.database.project_repo import list_projects  # noqa: E402
from src.execution.armed_manager import ArmedManager  # noqa: E402
from src.execution.execution_router import ExecutionRouter  # noqa: E402
from src.execution.news_guard import NewsGuard  # noqa: E402
from src.execution.paper_cex import PaperCex  # noqa: E402
from src.telegram_ui.bot_handlers import BotHandlers  # noqa: E402
from src.telegram_ui.lookup_service import LookupService  # noqa: E402
from src.telegram_ui.topic2_handlers import (  # noqa: E402
    Topic2Handlers,
    format_paper_tick_notifications,
)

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
    run_mode = settings.run_mode.strip().upper()
    is_paper = run_mode == "PAPER"
    if run_mode not in ("SCANNER_ONLY", "PAPER"):
        log.warning("RUN_MODE=%s chưa hỗ trợ, chạy như SCANNER_ONLY", settings.run_mode)
        run_mode = "SCANNER_ONLY"

    pairs = load_pairs()
    resolver = SymbolResolver()
    feed = CexFeed(resolver)
    handlers = BotHandlers(settings, pairs, LookupService(feed, pairs))

    db_engine = None
    session_factory = None
    router: Optional[ExecutionRouter] = None

    if is_paper:
        db_engine = create_async_db_engine()
        session_factory = create_session_factory(db_engine)
        paper_cex = PaperCex()
        armed_manager = ArmedManager()
        news_guard = NewsGuard()
        router = ExecutionRouter(paper_cex, armed_manager, news_guard, pairs)
        topic2 = Topic2Handlers(
            settings,
            session_factory,
            paper_cex,
            armed_manager,
            router,
            gate_fn=handlers._gate_or_hint,
            news_guard=news_guard,
        )
        handlers.topic2 = topic2

    async def paper_tick_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if session_factory is None or router is None:
            return
        # 1. Kiểm tra NewsGuard ngoài DB session
        news_res = await router.check_news_before_db()

        # 2. Mở session ngắn hạn lấy danh sách (project_id, symbol) cần tick giá
        targets: Set[Tuple[str, str]] = set()
        short_armed_symbols: Set[str] = set()
        async with session_scope(session_factory) as session:
            active_projects = await list_projects(session, status="ACTIVE")
            active_ids = [p.id for p in active_projects]
            if active_ids:
                trade_stmt = select(Trade.project_id, Trade.symbol).where(
                    Trade.project_id.in_(active_ids),
                    Trade.status.in_(ACTIVE_TRADE_STATUSES),
                )
                for pid, sym in (await session.execute(trade_stmt)).all():
                    targets.add((str(pid), str(sym).upper()))

                armed_stmt = select(
                    SignalRecord.project_id,
                    SignalRecord.symbol,
                    SignalRecord.side,
                ).where(
                    SignalRecord.project_id.in_(active_ids),
                    SignalRecord.status == "ARMED",
                )
                for pid, sym, side in (await session.execute(armed_stmt)).all():
                    if pid:
                        sym_u = str(sym).upper()
                        targets.add((str(pid), sym_u))
                        if str(side or "").lower() == "short":
                            short_armed_symbols.add(sym_u)

        if not targets:
            return

        # 3. Lấy giá ticker realtime và funding rate 24h ngoài DB session
        unique_symbols = sorted({sym for _, sym in targets})
        prices: Dict[str, Tuple[float, float, float]] = {}
        funding_rates: Dict[str, float] = {}
        for sym in unique_symbols:
            if "/" not in sym:
                continue
            base, quote = sym.split("/", 1)
            try:
                p = await feed.fetch_ticker_price(base, quote)
                prices[sym] = (p, p, p)
            except Exception as exc:  # noqa: BLE001 - fallback nến 15m
                log.warning(
                    "paper_tick_job ticker %s lỗi (%s), fallback nến 15m",
                    sym,
                    exc,
                )
                try:
                    res = await feed.fetch(base, quote, "15m")
                    if not res.df.empty:
                        last = res.df.iloc[-1]
                        prices[sym] = (float(last["close"]), float(last["high"]), float(last["low"]))
                except Exception as fb_exc:  # noqa: BLE001
                    log.warning("paper_tick_job bỏ qua %s: %s", sym, fb_exc)

        for sym in sorted(short_armed_symbols):
            if "/" not in sym:
                continue
            base, quote = sym.split("/", 1)
            try:
                funding_rates[sym] = await feed.fetch_funding_rate_24h_pct(base, quote)
            except Exception as exc:  # noqa: BLE001 - fail-open
                log.debug("paper_tick_job funding %s lỗi: %s", sym, exc)
                funding_rates[sym] = 0.0

        if not prices:
            return

        # 4. Mở session ngắn hạn xử lý tick cho từng cặp (project_id, symbol)
        notifications: list[str] = []
        async with session_scope(session_factory) as session:
            for pid, sym in sorted(targets):
                if sym not in prices:
                    continue
                close_p, high_p, low_p = prices[sym]
                try:
                    closed_trades, decisions = await router.process_tick(
                        session=session,
                        project_id=pid,
                        symbol=sym,
                        price=close_p,
                        high=high_p,
                        low=low_p,
                        funding_rate_24h_pct=funding_rates.get(sym, 0.0),
                        news_result=news_res,
                    )
                    notifications.extend(
                        format_paper_tick_notifications(pid, closed_trades, decisions)
                    )
                except Exception as exc:  # noqa: BLE001
                    log.warning("paper_tick_job lỗi xử lý %s/%s: %s", pid, sym, exc)

        # 5. Gửi thông báo vào Topic 2 sau khi đã đóng DB session
        for note in notifications:
            try:
                await handlers.post_admin(ctx.bot, note)
            except Exception as exc:  # noqa: BLE001
                log.warning("paper_tick_job không gửi được thông báo Topic 2: %s", exc)

    async def post_init(app: Application) -> None:
        if is_paper and db_engine is not None:
            await init_db(db_engine)

        jq = app.job_queue
        jq.run_daily(handlers.radar_job, time=dtime(7, 30, tzinfo=VN_TZ), name="radar_0730")
        jq.run_daily(handlers.radar_job, time=dtime(20, 0, tzinfo=VN_TZ), name="radar_2000")
        jq.run_repeating(handlers.new_zone_job, interval=600, first=90, name="new_zone_scan")
        if is_paper:
            jq.run_repeating(paper_tick_job, interval=60, first=30, name="paper_tick")

        commands = [
            BotCommand("plan", "Quét tức thì Watchlist (Topic 1)"),
            BotCommand("regime", "Chu kỳ Vĩ mô 2 Mùa & Trend Core 60%"),
            BotCommand("watchlist", "Danh sách cặp theo dõi (Topic 1)"),
            BotCommand("status", "Kiểm tra sức khỏe bot (Topic 2)"),
            BotCommand("help", "Xem bảng lệnh theo Topic"),
        ]
        if is_paper:
            commands.extend([
                BotCommand("projects", "Danh sách dự án (Topic 2)"),
                BotCommand("new_project", "Tạo dự án Paper mới (Topic 2)"),
                BotCommand("report", "Báo cáo + Equity Curve (Topic 2)"),
                BotCommand("positions", "Vị thế đang mở (Topic 2)"),
                BotCommand("armed", "Danh sách kèo ARMED (Topic 2)"),
                BotCommand("pnl", "Tổng hợp Net PnL (Topic 2)"),
                BotCommand("stop_all", "Dừng khẩn cấp 2 bước (Topic 2)"),
            ])
        try:
            await app.bot.set_my_commands(commands)
            log.info("Đã cập nhật Menu lệnh Telegram (%d lệnh, mode=%s)", len(commands), run_mode)
        except Exception as e:  # noqa: BLE001
            log.warning("Không cập nhật được Menu lệnh Telegram: %s", e)
        try:
            mode_label = "PAPER" if is_paper else "SCANNER_ONLY"
            await handlers.post_admin(
                app.bot,
                f"✅ <b>Bot sẵn sàng</b> · chế độ {mode_label}\n"
                "Radar 07:30 &amp; 20:00 (VN) · gõ /help để xem lệnh.",
            )
        except Exception as e:  # noqa: BLE001
            log.error("Boot ping lỗi (kiểm tra CHAT_ID / TOPIC_ADMIN_ID): %s", e)

    async def post_shutdown(app: Application) -> None:
        log.info("Đang tắt: đóng kết nối CCXT…")
        await feed.close()
        if db_engine is not None:
            await db_engine.dispose()

    app = (Application.builder().token(settings.telegram_bot_token)
           .post_init(post_init).post_shutdown(post_shutdown).build())
    handlers.register(app)
    return app


def acquire_instance_lock(lock_path: Optional[Path] = None):
    """Khóa file chống chạy trùng nhiều instance bot trên cùng máy (tránh Telegram Conflict)."""
    path = lock_path or (ROOT_DIR / "data" / ".bot.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+", encoding="utf-8")
    try:
        if sys.platform == "win32":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    fh.seek(0)
    fh.truncate()
    import os
    fh.write(f"{os.getpid()}\n")
    fh.flush()
    return fh


def main() -> None:
    lock_fh = acquire_instance_lock()
    if lock_fh is None:
        raise SystemExit("Bot đang chạy ở một cửa sổ/tiến trình khác (data/.bot.lock đang bị khóa).")
    try:
        app = build_application()
        log.info("Khởi động bot (polling)…")
        app.run_polling(drop_pending_updates=True, allowed_updates=["message", "edited_message", "callback_query"])
    finally:
        try:
            lock_fh.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    main()
