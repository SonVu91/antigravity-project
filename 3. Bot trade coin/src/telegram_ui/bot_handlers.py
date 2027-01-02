"""Handler Telegram: khóa ALLOWED_USER_IDS, phân Topic 1 (Tra cứu & Radar) / Topic 2 (Quản trị)."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from typing import TYPE_CHECKING, Dict, List, Optional, Sequence, Set, Tuple

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction, ParseMode
from telegram.error import BadRequest
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, TypeHandler, filters)

from config.settings import Settings
from src.core.analysis import near_miss_zones, radar_signals
from src.core.models import Signal
from src.data.cex_feed import FeedError
from src.data.symbol_resolver import SymbolNotFound
from src.telegram_ui import formatters as fm
from src.telegram_ui.command_parser import ParseError, parse_lookup
from src.telegram_ui.lookup_service import LookupService
from src.visualizer import chart_renderer as cr

if TYPE_CHECKING:
    from src.telegram_ui.topic2_handlers import Topic2Handlers

log = logging.getLogger(__name__)

RADAR_TIMEFRAMES = ("4h", "1d")
LOOKUP_CMDS = {"plan", "watchlist"}
ADMIN_CMDS = {"status"}


def rss_mb() -> Optional[float]:
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        get_mem = getattr(ctypes.windll.psapi, "GetProcessMemoryInfo", None) or kernel32.K32GetProcessMemoryInfo
        get_mem.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        get_mem.restype = wintypes.BOOL
        h = kernel32.GetCurrentProcess()
        if get_mem(h, ctypes.byref(pmc), pmc.cb):
            return pmc.WorkingSetSize / 1048576
    except Exception:  # noqa: BLE001
        pass
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    except Exception:  # noqa: BLE001
        return None


async def safe_edit_text(message, text: str, **kw) -> None:
    """Bỏ qua lỗi vô hại `Message is not modified`."""
    try:
        await message.edit_text(text, **kw)
    except BadRequest as e:
        if "message is not modified" not in str(e).lower():
            raise


def scanner_keyboard(base: str, quote: str, exchange: Optional[str]) -> InlineKeyboardMarkup:
    """SCANNER_ONLY: ẩn toàn bộ nút đặt lệnh, chỉ giữ [🔍 Xem MTF]."""
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔍 Xem MTF", callback_data=fm.mtf_callback(base, quote, exchange))]])


class BotHandlers:
    def __init__(
        self,
        settings: Settings,
        pairs_cfg: dict,
        service: LookupService,
        topic2: Optional[Topic2Handlers] = None,
    ):
        self.s = settings
        self.cfg = pairs_cfg
        self.service = service
        self.topic2 = topic2
        self.allowed: Set[int] = set(settings.allowed_user_id_list)
        self.started = time.time()
        self.last_radar: Optional[str] = None
        self._last_macro_regime: Optional[str] = None
        self._last_candle: Dict[Tuple[str, str], object] = {}
        self._seen_zones: Dict[Tuple[str, str], Set[tuple]] = {}
        self._sem = asyncio.Semaphore(3)

    # ------------------------------------------------------------ đăng ký
    def register(self, app: Application) -> None:
        app.add_handler(TypeHandler(Update, self.log_update), group=-1)
        app.add_handler(CommandHandler("help", self.cmd_help))
        app.add_handler(CommandHandler("start", self.cmd_help))
        app.add_handler(CommandHandler("plan", self.cmd_plan))
        app.add_handler(CommandHandler("regime", self.cmd_regime))
        app.add_handler(CommandHandler("watchlist", self.cmd_watchlist))
        app.add_handler(CommandHandler("status", self.cmd_status))
        app.add_handler(MessageHandler(filters.TEXT & filters.Regex(r"^\s*\?"), self.on_query))
        app.add_handler(CallbackQueryHandler(self.on_mtf_callback, pattern=r"^mtf:"))
        if self.topic2 is not None:
            self.topic2.register(app)
        app.add_error_handler(self.on_error)

    # ------------------------------------------------------------ kiểm soát truy cập
    def _is_allowed_user(self, update: Update) -> bool:
        u = update.effective_user
        return bool(u and u.id in self.allowed)  # danh sách rỗng = khóa tất cả

    @staticmethod
    def _to_int(v) -> Optional[int]:
        try:
            return int(str(v).strip())
        except (TypeError, ValueError):
            return None

    def _topic_block_reason(self, update: Update, kind: str) -> Optional[str]:
        """Trả về lý do bị chặn theo chat/topic, hoặc None nếu hợp lệ."""
        chat = update.effective_chat
        if chat is None or chat.type == "private":
            return None
        msg = update.effective_message
        thread = msg.message_thread_id if msg else None
        lookup_id, admin_id = self.s.telegram_topic_lookup_id, self.s.telegram_topic_admin_id
        cfg_chat = self._to_int(self.s.telegram_chat_id)
        if cfg_chat is not None and chat.id != cfg_chat:
            return f"sai chat_id (cấu hình {cfg_chat}, nhận {chat.id})"
        if not thread:
            return "tin ở Topic General (không có thread_id)"
        if kind == "lookup" and lookup_id and thread != lookup_id:
            return f"lệnh tra cứu chỉ dùng ở Topic {lookup_id}, nhận thread {thread}"
        if kind == "admin" and admin_id and thread != admin_id:
            return f"lệnh quản trị chỉ dùng ở Topic {admin_id}, nhận thread {thread}"
        if kind == "any" and (lookup_id or admin_id) and thread not in {lookup_id, admin_id}:
            return f"thread {thread} không thuộc Topic {lookup_id}/{admin_id}"
        return None

    def _topic_ok(self, update: Update, kind: str) -> bool:
        return self._topic_block_reason(update, kind) is None

    async def log_update(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        """Log INFO mọi update tới bot (không chặn, handler khác vẫn chạy)."""
        m, u, c = update.effective_message, update.effective_user, update.effective_chat
        text = ((m.text or m.caption or "") if m else "")[:60].replace("\n", " ")
        extra = ""
        if m and m.sender_chat:
            extra = f" sender_chat={m.sender_chat.id} (gửi ẩn danh?)"
        log.info("Nhận update: user_id=%s chat_id=%s thread_id=%s text=%r%s",
                 u.id if u else None, c.id if c else None,
                 m.message_thread_id if m else None, text, extra)

    def _gate(self, update: Update, kind: str) -> bool:
        u = update.effective_user
        if not self._is_allowed_user(update):
            log.info("BỊ CHẶN: user_id=%s không nằm trong ALLOWED_USER_IDS%s", u.id if u else None,
                     " (có thể đang bật Remain Anonymous)" if update.effective_message
                     and update.effective_message.sender_chat else "")
            return False
        reason = self._topic_block_reason(update, kind)
        if reason:
            log.info("BỊ CHẶN: %s", reason)
            return False
        log.info("CHO PHÉP lệnh '%s' từ user_id=%s", kind, u.id)
        return True

    def _wrong_topic_hint(self, update: Update, kind: str) -> Optional[str]:
        if not self._is_allowed_user(update):
            return None
        chat = update.effective_chat
        if chat is None or chat.type == "private":
            return None
        msg = update.effective_message
        thread = msg.message_thread_id if msg else None
        if not thread:
            return None
        cfg_chat = self._to_int(self.s.telegram_chat_id)
        if cfg_chat is not None and chat.id != cfg_chat:
            return None
        lookup_id, admin_id = self.s.telegram_topic_lookup_id, self.s.telegram_topic_admin_id
        if kind == "lookup" and admin_id and thread == admin_id:
            return "ℹ️ Lệnh tra cứu/radar chỉ dùng ở Topic 1 (Tra cứu & Radar)."
        if kind == "admin" and lookup_id and thread == lookup_id:
            return "ℹ️ Lệnh quản trị chỉ dùng ở Topic 2 (Quản trị & Lệnh)."
        return None

    async def _gate_or_hint(self, update: Update, kind: str) -> bool:
        if self._gate(update, kind):
            return True
        hint = self._wrong_topic_hint(update, kind)
        if hint and update.effective_message:
            await update.effective_message.reply_text(hint)
        return False

    # ------------------------------------------------------------ lệnh
    async def cmd_help(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate_or_hint(update, "any"):
            return
        await update.effective_message.reply_text(
            fm.help_text(run_mode=self.s.run_mode),
            parse_mode=ParseMode.HTML,
        )

    async def cmd_watchlist(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate_or_hint(update, "lookup"):
            return
        await update.effective_message.reply_text(fm.watchlist_text(self.cfg), parse_mode=ParseMode.HTML)

    async def cmd_status(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate_or_hint(update, "admin"):
            return
        await update.effective_message.reply_text(fm.status_text(self.status_info()), parse_mode=ParseMode.HTML)

    def status_info(self) -> dict:
        res = self.service.feed.resolver
        ram = rss_mb()
        up = int(time.time() - self.started)
        info = {
            "Chế độ": self.s.run_mode,
            "Uptime": f"{up // 3600}h{up % 3600 // 60:02d}m",
            "Sàn đã nạp markets": ", ".join(res.loaded_exchanges()) or "chưa",
            "Cache nến": len(self.service.feed._cache),
            "Radar gần nhất": self.last_radar or "chưa chạy",
            "Chu kỳ vĩ mô": self._last_macro_regime or "chưa quét (/regime)",
            "RAM": f"{ram:.0f} MB" if ram else "n/a",
        }
        if self.topic2 is not None:
            if self.topic2.watchdog is not None:
                ws_st = self.topic2.watchdog.status()
                info["Watchdog"] = f"{ws_st.mode} (reconnect={ws_st.reconnect_count})"
            if self.topic2.news_guard is not None:
                ng = self.topic2.news_guard.check_calendar()
                info["NewsGuard"] = f"BLOCKED ({ng.reason})" if ng.blocked else "OK"
        return info

    async def cmd_regime(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate_or_hint(update, "any"):
            return
        st = await self.service.macro_regime()
        if st is None:
            await update.effective_message.reply_text("⚠️ Không lấy được dữ liệu Chu kỳ Vĩ mô (BTC 1D).")
            return
        self._last_macro_regime = st.regime
        await update.effective_message.reply_text(
            fm.macro_regime_report(st, capital_usdt=1000.0),
            parse_mode=ParseMode.HTML,
        )

    async def cmd_plan(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate_or_hint(update, "lookup"):
            return
        msg = await update.effective_message.reply_text("⏳ Đang quét Watchlist…")
        items, near_misses = await self.scan_watchlist_detailed()
        fn = getattr(self.service, "macro_regime", None)
        reg = await fn() if callable(fn) else None
        reg_line = None
        if reg is not None:
            self._last_macro_regime = reg.regime
            reg_line = fm.macro_regime_line(reg)
        await safe_edit_text(
            msg,
            fm.radar_text(
                "🎯 /plan — Radar tức thì",
                items,
                run_mode=self.s.run_mode,
                min_rr=self.service.min_net_rr,
                near_misses=near_misses,
                tier2_enabled=self.service.tier2_enabled,
                regime_line=reg_line,
            ),
            parse_mode=ParseMode.HTML,
        )
        await self._maybe_publish_paper_cards(ctx.bot, items)

    # ------------------------------------------------------------ tra cứu
    async def on_query(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate_or_hint(update, "lookup"):
            return
        msg = update.effective_message
        try:
            q = parse_lookup(msg.text)
        except ParseError as e:
            await msg.reply_text(f"⚠️ {e}\nGõ /help để xem cú pháp.")
            return
        await ctx.bot.send_chat_action(msg.chat_id, ChatAction.UPLOAD_PHOTO,
                                       message_thread_id=msg.message_thread_id)
        try:
            if q.mtf:
                await self._send_mtf(msg, q.base, q.quote, q.exchange)
                return
            res = await self.service.lookup(q.base, q.quote, q.timeframe, q.exchange)
            png = await cr.render_lookup_chart(res.feed.df, res.analysis)
            caption = fm.lookup_caption(
                res.analysis,
                res.feed.exchange,
                res.feed.synthetic,
                run_mode=self.s.run_mode,
            )
            await msg.reply_photo(png, caption=caption, parse_mode=ParseMode.HTML,
                                  reply_markup=scanner_keyboard(q.base, q.quote, q.exchange))
        except SymbolNotFound as e:
            await msg.reply_text(f"❌ {e}")
        except FeedError as e:
            await msg.reply_text(f"❌ {e}")

    async def _send_mtf(self, msg, base: str, quote: str, exchange: Optional[str]) -> None:
        results = await self.service.mtf(base, quote, exchange)
        png = await cr.render_mtf_chart([(r.feed.df, r.analysis) for r in results])
        caption = fm.mtf_caption(results[-1].feed.symbol, results[-1].feed.exchange,
                                 [r.analysis for r in results])
        await msg.reply_photo(png, caption=caption, parse_mode=ParseMode.HTML)

    async def on_mtf_callback(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        q = update.callback_query
        if q is None:
            return
        if not self._gate(update, "lookup"):
            if self._wrong_topic_hint(update, "lookup"):
                await q.answer("Dùng ở Topic 1 (Tra cứu & Radar)", show_alert=False)
            else:
                await q.answer()
            return
        await q.answer("Đang dựng MTF…")
        try:
            _, base, quote, exch = (q.data.split(":") + [""] * 4)[:4]
            await self._send_mtf(q.message, base, quote, exch or None)
        except (SymbolNotFound, FeedError) as e:
            await q.message.reply_text(f"❌ {e}")

    async def on_error(self, update: object, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        err = ctx.error
        if isinstance(err, BadRequest) and "message is not modified" in str(err).lower():
            return
        log.error("Lỗi handler: %s", err, exc_info=err)
        if isinstance(update, Update) and update.effective_message:
            try:
                await update.effective_message.reply_text("⚠️ Có lỗi khi xử lý lệnh, thử lại sau.")
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ Radar
    def _pairs(self) -> List[Tuple[str, str]]:
        return [tuple(s.split("/")) for s in self.cfg.get("watchlist", {})]

    async def _scan_one_detailed(self, base: str, quote: str, tf: str) -> Tuple[List[Tuple[str, str, Signal]], List[tuple]]:
        async with self._sem:
            try:
                res = await self.service.lookup(base, quote, tf)
            except Exception as e:  # noqa: BLE001 - 1 cặp lỗi không làm hỏng cả vòng quét
                log.warning("Radar bỏ qua %s/%s %s: %s", base, quote, tf, e)
                return [], []
        pmax = self.service.proximal_max(base, quote, tf)
        allow_t2 = self.service.tier2_enabled and tf in self.service.auto_timeframes
        sigs = radar_signals(
            res.analysis,
            pmax,
            min_rr=self.service.min_net_rr,
            allowed_engines=self.service.enabled_engines,
            allow_tier2=allow_t2,
            tier2_min_score=self.service.tier2_min_score,
        )
        near = near_miss_zones(
            res.analysis,
            pmax,
            min_rr=self.service.min_net_rr,
            allowed_engines=self.service.enabled_engines,
            allow_tier2=allow_t2,
            tier2_min_score=self.service.tier2_min_score,
        )
        return (
            [(res.analysis.symbol, tf, s) for s in sigs],
            [(res.analysis.symbol, tf, z, d, reason) for z, d, reason in near],
        )

    async def _scan_one(self, base: str, quote: str, tf: str) -> List[Tuple[str, str, Signal]]:
        sigs, _ = await self._scan_one_detailed(base, quote, tf)
        return sigs

    async def scan_watchlist_detailed(
        self, timeframes: Tuple[str, ...] = RADAR_TIMEFRAMES
    ) -> Tuple[List[Tuple[str, str, Signal]], List[tuple]]:
        tasks = [self._scan_one_detailed(b, q, tf) for b, q in self._pairs() for tf in timeframes]
        out_sigs: List[Tuple[str, str, Signal]] = []
        out_near: List[tuple] = []
        for sigs, near in await asyncio.gather(*tasks):
            out_sigs += sigs
            out_near += near
        out_near.sort(key=lambda x: (-x[2].score, abs(x[3])))
        return out_sigs, out_near[:5]

    async def scan_watchlist(self, timeframes: Tuple[str, ...] = RADAR_TIMEFRAMES) -> List[Tuple[str, str, Signal]]:
        sigs, _ = await self.scan_watchlist_detailed(timeframes)
        return sigs

    async def _post_lookup_topic(self, bot, text: str) -> None:
        if not self.s.telegram_chat_id:
            log.warning("Chưa cấu hình TELEGRAM_CHAT_ID, bỏ qua gửi Radar")
            return
        await bot.send_message(self.s.telegram_chat_id, text, parse_mode=ParseMode.HTML,
                               message_thread_id=self.s.telegram_topic_lookup_id or None,
                               disable_notification=True)

    async def post_admin(self, bot, text: str) -> None:
        if not self.s.telegram_chat_id:
            return
        await bot.send_message(self.s.telegram_chat_id, text, parse_mode=ParseMode.HTML,
                               message_thread_id=self.s.telegram_topic_admin_id or None)

    async def _maybe_publish_paper_cards(
        self,
        bot,
        items: Sequence[Tuple[str, str, Signal]],
    ) -> None:
        if self.topic2 is None or self.s.run_mode.upper() != "PAPER" or not items:
            return
        try:
            await self.topic2.publish_signal_cards(
                bot,
                items,
                allowed_timeframes=self.service.auto_timeframes,
            )
        except Exception as exc:  # noqa: BLE001 - lỗi gửi Topic 2 không làm gián đoạn Radar Topic 1
            log.warning("Không thể gửi thẻ kèo sang Topic 2: %s", exc)

    async def radar_job(self, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        """Radar định kỳ 07:30 / 20:00 giờ VN -> Topic 1 + cảnh báo Chuyển Mùa -> Topic 2."""
        items, near_misses = await self.scan_watchlist_detailed()
        fn = getattr(self.service, "macro_regime", None)
        reg = await fn() if callable(fn) else None
        reg_line = None
        if reg is not None:
            prev_reg = self._last_macro_regime
            self._last_macro_regime = reg.regime
            reg_line = fm.macro_regime_line(reg)
            if (prev_reg is not None and prev_reg != reg.regime) or (prev_reg is None and reg.switched_today):
                try:
                    await self.post_admin(
                        ctx.bot,
                        fm.macro_regime_report(reg, is_switch_alert=True),
                    )
                except Exception as exc:  # noqa: BLE001
                    log.warning("Không gửi được cảnh báo Chuyển Mùa Topic 2: %s", exc)
        self.last_radar = datetime.now().strftime("%d/%m %H:%M")
        log.info(
            "Radar định kỳ hoàn tất: %d kèo đạt lọc, %d vùng sát nút, regime=%s",
            len(items),
            len(near_misses),
            self._last_macro_regime or "n/a",
        )
        await self._post_lookup_topic(
            ctx.bot,
            fm.radar_text(
                "🎯 Radar định kỳ",
                items,
                run_mode=self.s.run_mode,
                min_rr=self.service.min_net_rr,
                near_misses=near_misses,
                tier2_enabled=self.service.tier2_enabled,
                regime_line=reg_line,
            ),
        )
        await self._maybe_publish_paper_cards(ctx.bot, items)

    async def _check_new_zone(self, bot, base: str, quote: str, tf: str) -> None:
        key = (f"{base}/{quote}", tf)
        async with self._sem:
            try:
                res = await self.service.lookup(base, quote, tf)
            except Exception as e:  # noqa: BLE001
                log.warning("new_zone_job %s %s: %s", key[0], tf, e)
                return
        an = res.analysis
        if self._last_candle.get(key) == an.last_ts:
            return
        self._last_candle[key] = an.last_ts
        allow_t2 = self.service.tier2_enabled and tf in self.service.auto_timeframes
        cur = {
            (z.kind, round(z.proximal, 8))
            for z in an.zones
            if z.grade in ("S", "A") or (allow_t2 and z.grade == "B" and z.score >= self.service.tier2_min_score and z.touch_count == 0 and z.bos)
        }
        prev = self._seen_zones.get(key)
        self._seen_zones[key] = cur
        if prev is None or not (cur - prev):  # lần đầu chỉ ghi nhận nền
            return
        sigs = radar_signals(
            an,
            self.service.proximal_max(base, quote, tf),
            min_rr=self.service.min_net_rr,
            allowed_engines=self.service.enabled_engines,
            allow_tier2=allow_t2,
            tier2_min_score=self.service.tier2_min_score,
        )
        if sigs:
            zone_items = [(an.symbol, tf, s) for s in sigs]
            await self._post_lookup_topic(
                bot,
                fm.radar_text(
                    f"🆕 Vùng mới sau đóng nến {tf}",
                    zone_items,
                    run_mode=self.s.run_mode,
                    min_rr=self.service.min_net_rr,
                    tier2_enabled=self.service.tier2_enabled,
                ),
            )
            await self._maybe_publish_paper_cards(bot, zone_items)

    async def new_zone_job(self, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        """Sau khi đóng nến 4h/1d: nếu xuất hiện vùng S/A mới thì đẩy kèo vào Topic 1."""
        tasks = [self._check_new_zone(ctx.bot, b, q, tf)
                 for b, q in self._pairs() for tf in RADAR_TIMEFRAMES]
        await asyncio.gather(*tasks)
