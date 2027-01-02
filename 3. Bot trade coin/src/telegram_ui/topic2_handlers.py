"""Handler Topic 2 (Quản trị dự án, Paper Trading, /report, /stop_all, nút ARMED)."""
from __future__ import annotations

import html
import logging
import math
import re
from typing import Awaitable, Callable, List, Optional, Sequence, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from config.settings import Settings
from src.core.models import Signal
from src.core.project_manager import ACTIVE_TRADE_STATUSES
from src.data.ws_watchdog import WsWatchdog
from src.database.db_session import session_scope
from src.database.orm_models import Project, SignalRecord, Trade
from src.database.project_repo import (
    adjust_project_capital,
    create_project,
    get_project,
    get_project_analytics,
    list_projects,
    set_project_status,
)
from src.execution.armed_manager import ArmedManager
from src.execution.execution_router import ExecutionRouter, RoutingDecision
from src.execution.news_guard import NewsGuard
from src.execution.paper_cex import PaperCex
from src.telegram_ui import formatters as fm
from src.visualizer import chart_renderer as cr

log = logging.getLogger(__name__)

_ARM_CB_RE = re.compile(r"^arm:(\d+):(s|c)$")
_ARM_PICK_CB_RE = re.compile(r"^armp:(\d+):(.+)$")
_STOPALL_CB_RE = re.compile(r"^stopall:(confirm|cancel)$")


async def _safe_edit_text(message, text: str, **kw) -> None:
    """Bỏ qua lỗi vô hại `Message is not modified`."""
    try:
        await message.edit_text(text, **kw)
    except BadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise


def signal_card_keyboard(signal_id: int) -> InlineKeyboardMarkup:
    """Bàn phím 2 nút [Arm kèo] / [Bỏ qua] cho thẻ kèo Topic 2 (callback_data <= 64 bytes)."""
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🎯 Arm kèo", callback_data=f"arm:{signal_id}:s"),
                InlineKeyboardButton("✖ Bỏ qua", callback_data=f"arm:{signal_id}:c"),
            ]
        ]
    )


def format_signal_card(signal_id: int, symbol: str, timeframe: str, sig: Signal) -> str:
    """Format nội dung thẻ kèo HTML gọn (<= 950 ký tự) gửi vào Topic 2."""
    side_label = "LONG SPOT" if sig.side.lower() == "long" else "SHORT FUTURES"
    is_t2 = "TIER2" in (sig.note or "") or (sig.grade == "B")
    tier_tag = (
        f"TIER 2 TACTICAL ({sig.quality_multiplier:.2f}x)"
        if is_t2
        else f"TIER 1 CORE ({sig.quality_multiplier:.2f}x)"
    )
    lines = [
        f"<b>🎯 THẺ KÈO #{signal_id} — {html.escape(symbol)} ({html.escape(timeframe)})</b>",
        f"• Phân tầng: <b>{html.escape(tier_tag)}</b>",
        f"• Engine: <b>{html.escape(sig.engine)}</b> · Hướng: <b>{side_label}</b>",
        f"• Hạng: <b>{html.escape(sig.grade)}</b> (Điểm: <b>{int(sig.score)}</b>) · TP Mode: <code>{html.escape(sig.tp_mode)}</code>",
        f"• Entry: <code>{fm.fmt_price(sig.entry)}</code> · SL: <code>{fm.fmt_price(sig.sl)}</code>",
        f"• TP2: <code>{fm.fmt_price(sig.tp2)}</code> · Net R:R: <b>{sig.net_rr:.2f}</b>",
    ]
    return fm.fit_caption(lines, limit=fm.CAPTION_LIMIT)


def format_paper_tick_notifications(
    project_id: str,
    closed_trades: Sequence[Trade],
    decisions: Sequence[RoutingDecision],
) -> List[str]:
    """Tạo danh sách thông báo HTML gửi Topic 2 sau khi đóng DB session của paper_tick_job."""
    notes: List[str] = []
    pid_esc = html.escape(str(project_id))

    for t in closed_trades:
        pnl_usdt = float(t.net_pnl_usdt or 0.0)
        pnl_r = float(t.net_pnl_r or 0.0)
        header = "🟢 <b>CHỐT TP</b>" if pnl_usdt >= 0.0 else "🔴 <b>ĐÓNG SL/LỆNH</b>"
        reason = html.escape(str(t.exit_reason or "CLOSED"))
        notes.append(
            f"{header} — <b>{pid_esc}</b> · <b>{html.escape(t.symbol)}</b> ({html.escape(t.side.upper())})\n"
            f"• Lý do: <code>{reason}</code>\n"
            f"• Net PnL: <b>{pnl_usdt:+.2f} USDT</b> (<code>{pnl_r:+.2f}R</code>)"
        )

    for d in decisions:
        sym_esc = html.escape(str(d.symbol))
        if d.executed and d.trade is not None:
            t = d.trade
            notes.append(
                f"⚡ <b>KHỚP LỆNH PAPER</b> — <b>{pid_esc}</b> · <b>{html.escape(t.symbol)}</b> "
                f"({html.escape(t.side.upper())} {html.escape(t.market_type.upper())})\n"
                f"• Entry: <code>{fm.fmt_price(t.entry_price)}</code> · "
                f"SL: <code>{fm.fmt_price(t.sl_price)}</code> · "
                f"TP2: <code>{fm.fmt_price(t.tp2_price)}</code>\n"
                f"• Khối lượng: <code>{t.filled_qty:.6f}</code> · Đòn bẩy: <code>{t.leverage}x</code>"
            )
        elif not d.executed:
            sig_tag = f" #{d.signal_id}" if d.signal_id is not None else ""
            reason_esc = html.escape(str(d.reason or "BLOCKED"))
            msg = (
                f"⛔ <b>BỎ QUA KÈO{sig_tag}</b> — <b>{pid_esc}</b> · <b>{sym_esc}</b>\n"
                f"• Lý do: <code>{reason_esc}</code>"
            )
            if d.warning:
                msg += f"\n• Cảnh báo: {html.escape(str(d.warning))}"
            notes.append(msg)

    return notes


class Topic2Handlers:
    """Nhóm lệnh quản trị dự án & Paper Trading chạy trên Topic 2 (khóa ALLOWED_USER_IDS)."""

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        paper_cex: PaperCex,
        armed_manager: ArmedManager,
        execution_router: ExecutionRouter,
        *,
        gate_fn: Callable[[Update, str], Awaitable[bool]],
        news_guard: Optional[NewsGuard] = None,
        watchdog: Optional[WsWatchdog] = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.paper_cex = paper_cex
        self.armed_manager = armed_manager
        self.execution_router = execution_router
        self._gate = gate_fn
        self.news_guard = news_guard
        self.watchdog = watchdog

    def register(self, app: Application) -> None:
        app.add_handler(CommandHandler("projects", self.cmd_projects))
        app.add_handler(CommandHandler("new_project", self.cmd_new_project))
        app.add_handler(CommandHandler("report", self.cmd_report))
        app.add_handler(CommandHandler("adjust_project", self.cmd_adjust_project))
        app.add_handler(CommandHandler("pause_project", self.cmd_pause_project))
        app.add_handler(CommandHandler("resume_project", self.cmd_resume_project))
        app.add_handler(CommandHandler("close_project", self.cmd_close_project))
        app.add_handler(CommandHandler("armed", self.cmd_armed))
        app.add_handler(CommandHandler("positions", self.cmd_positions))
        app.add_handler(CommandHandler("pnl", self.cmd_pnl))
        app.add_handler(CommandHandler("stop_all", self.cmd_stop_all))
        app.add_handler(
            CallbackQueryHandler(
                self.on_stop_all_callback,
                pattern=r"^stopall:(confirm|cancel)$",
            )
        )
        app.add_handler(
            CallbackQueryHandler(
                self.on_arm_callback,
                pattern=r"^arm:(\d+):(s|c)$",
            )
        )
        app.add_handler(
            CallbackQueryHandler(
                self.on_arm_pick_callback,
                pattern=r"^armp:",
            )
        )

    # ------------------------------------------------------------ Dự án
    async def cmd_projects(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate(update, "admin"):
            return
        async with session_scope(self.session_factory) as session:
            projects = await list_projects(session)
            rows = [
                (
                    p.id,
                    p.status,
                    float(p.spot_usdt_available),
                    float(p.futures_usdt_available),
                    p.project_type,
                )
                for p in projects
            ]

        if not rows:
            await update.effective_message.reply_text(
                "Chưa có dự án nào. Tạo mới bằng: <code>/new_project PRJ_PAPER_1000 1000</code>",
                parse_mode=ParseMode.HTML,
            )
            return

        lines = ["<b>📂 Danh sách Dự án</b>"]
        for pid, status, spot, fut, ptype in rows:
            total = spot + fut
            lines.append(
                f"• <b>{html.escape(pid)}</b> [{html.escape(status)} · {html.escape(ptype)}] — "
                f"Spot: <code>${spot:,.2f}</code> | Fut: <code>${fut:,.2f}</code> | "
                f"Tổng rảnh: <b>${total:,.2f}</b>"
            )
        await update.effective_message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

    async def cmd_new_project(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate(update, "admin"):
            return
        args = ctx.args or []
        usage = (
            "⚠️ Cú pháp: <code>/new_project &lt;id&gt; &lt;capital&gt; "
            "[USDT_TRADE|COIN_ROTATOR] [COMPOUND|FIXED_BASE]</code>\n"
            "Ví dụ: <code>/new_project PRJ_PAPER_1000 1000</code>"
        )
        if len(args) < 2 or len(args) > 4:
            await update.effective_message.reply_text(usage, parse_mode=ParseMode.HTML)
            return

        project_id = args[0].strip()
        try:
            capital = float(args[1])
        except ValueError:
            await update.effective_message.reply_text(
                f"❌ Số vốn không hợp lệ: <code>{html.escape(args[1])}</code>\n{usage}",
                parse_mode=ParseMode.HTML,
            )
            return

        project_type = args[2].strip().upper() if len(args) >= 3 else "USDT_TRADE"
        compound_mode = args[3].strip().upper() if len(args) >= 4 else "COMPOUND"

        error_msg: Optional[str] = None
        created_summary: Optional[tuple[str, str, str, float, float]] = None
        async with session_scope(self.session_factory) as session:
            existing = await get_project(session, project_id)
            if existing is not None:
                error_msg = f"❌ Dự án <b>{html.escape(project_id)}</b> đã tồn tại."
            else:
                try:
                    proj = await create_project(
                        session=session,
                        project_id=project_id,
                        name=project_id,
                        initial_capital=capital,
                        project_type=project_type,
                        compound_mode=compound_mode,
                        is_paper=True,
                    )
                    created_summary = (
                        proj.id,
                        proj.project_type,
                        proj.compound_mode,
                        float(proj.spot_usdt_available),
                        float(proj.futures_usdt_available),
                    )
                except ValueError as exc:
                    error_msg = f"❌ Tham số không hợp lệ: {html.escape(str(exc))}\n{usage}"

        if error_msg is not None:
            await update.effective_message.reply_text(error_msg, parse_mode=ParseMode.HTML)
            return

        pid, ptype, cmode, spot, fut = created_summary  # type: ignore[misc]
        await update.effective_message.reply_text(
            f"✅ Đã tạo dự án Paper <b>{html.escape(pid)}</b> ({html.escape(ptype)} · {html.escape(cmode)})\n"
            f"• Ngăn Spot: <code>${spot:,.2f}</code>\n"
            f"• Ngăn Futures: <code>${fut:,.2f}</code>",
            parse_mode=ParseMode.HTML,
        )

    async def cmd_report(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate(update, "admin"):
            return
        args = ctx.args or []
        if len(args) != 1:
            await update.effective_message.reply_text(
                "⚠️ Cú pháp: <code>/report &lt;project_id&gt;</code>",
                parse_mode=ParseMode.HTML,
            )
            return

        project_id = args[0].strip()
        error_msg: Optional[str] = None
        metrics = None
        points = []
        async with session_scope(self.session_factory) as session:
            try:
                metrics, points = await get_project_analytics(session, project_id)
            except ValueError as exc:
                error_msg = f"❌ {html.escape(str(exc))}"

        if error_msg is not None or metrics is None:
            await update.effective_message.reply_text(
                error_msg or "❌ Không tìm thấy dự án.",
                parse_mode=ParseMode.HTML,
            )
            return

        png = await cr.render_equity_curve_chart(project_id, points, metrics)
        pf_txt = "∞" if math.isinf(metrics.profit_factor) else f"{metrics.profit_factor:.2f}"
        caption = fm.fit_caption(
            [
                f"<b>📊 Báo cáo Dự án {html.escape(project_id)}</b>",
                f"• Số lệnh đóng: <b>{metrics.total_trades}</b> (W {metrics.wins} / L {metrics.losses})",
                f"• WinRate: <b>{metrics.win_rate_pct:.1f}%</b> · PF: <b>{pf_txt}</b>",
                f"• Net PnL: <b>{metrics.net_pnl_usdt:+,.2f} USDT</b> · Avg R: <b>{metrics.avg_r:+.2f}R</b>",
                f"• TWR ROI: <b>{metrics.twr_roi_pct:+.2f}%</b> · MaxDD: <b>{metrics.max_drawdown_pct:.2f}%</b>",
                f"• Equity hiện tại: <b>${metrics.current_equity_usdt:,.2f}</b>",
            ],
            limit=fm.CAPTION_LIMIT,
        )
        await update.effective_message.reply_photo(
            png,
            caption=caption,
            parse_mode=ParseMode.HTML,
        )

    async def cmd_adjust_project(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate(update, "admin"):
            return
        args = ctx.args or []
        usage = (
            "⚠️ Cú pháp: <code>/adjust_project &lt;id&gt; &lt;topup|withdraw&gt; "
            "&lt;amount&gt; [spot|futures]</code>"
        )
        if len(args) < 3 or len(args) > 4:
            await update.effective_message.reply_text(usage, parse_mode=ParseMode.HTML)
            return

        project_id = args[0].strip()
        action = args[1].strip().upper()
        try:
            amount = float(args[2])
        except ValueError:
            await update.effective_message.reply_text(
                f"❌ Số tiền không hợp lệ: <code>{html.escape(args[2])}</code>\n{usage}",
                parse_mode=ParseMode.HTML,
            )
            return
        bucket = args[3].strip().upper() if len(args) == 4 else "SPOT"

        error_msg: Optional[str] = None
        updated_balances: Optional[tuple[float, float]] = None
        async with session_scope(self.session_factory) as session:
            try:
                proj, _ev = await adjust_project_capital(
                    session=session,
                    project_id=project_id,
                    action=action,
                    bucket=bucket,
                    amount_usdt=amount,
                    note="telegram_adjust",
                )
                updated_balances = (
                    float(proj.spot_usdt_available),
                    float(proj.futures_usdt_available),
                )
            except ValueError as exc:
                error_msg = f"❌ {html.escape(str(exc))}"

        if error_msg is not None or updated_balances is None:
            await update.effective_message.reply_text(
                error_msg or "❌ Điều chỉnh vốn thất bại.",
                parse_mode=ParseMode.HTML,
            )
            return

        spot, fut = updated_balances
        await update.effective_message.reply_text(
            f"✅ Đã ghi nhận <b>{html.escape(action)}</b> <code>${amount:,.2f}</code> "
            f"vào ngăn <b>{html.escape(bucket)}</b> của <b>{html.escape(project_id)}</b>\n"
            f"• Spot rảnh: <code>${spot:,.2f}</code>\n"
            f"• Futures rảnh: <code>${fut:,.2f}</code>",
            parse_mode=ParseMode.HTML,
        )

    async def _change_project_status(
        self,
        update: Update,
        ctx: ContextTypes.DEFAULT_TYPE,
        target_status: str,
        cmd_name: str,
    ) -> None:
        if not await self._gate(update, "admin"):
            return
        args = ctx.args or []
        if len(args) != 1:
            await update.effective_message.reply_text(
                f"⚠️ Cú pháp: <code>/{cmd_name} &lt;project_id&gt;</code>",
                parse_mode=ParseMode.HTML,
            )
            return

        project_id = args[0].strip()
        error_msg: Optional[str] = None
        final_status: Optional[str] = None
        async with session_scope(self.session_factory) as session:
            try:
                if target_status == "CLOSING":
                    proj = await get_project(session, project_id)
                    if proj is None:
                        raise ValueError(f"Project not found: {project_id!r}")
                    desired = "ARCHIVED" if proj.status == "CLOSING" else "CLOSING"
                    proj = await set_project_status(session, project_id, desired)
                else:
                    proj = await set_project_status(session, project_id, target_status)
                final_status = proj.status
            except ValueError as exc:
                error_msg = f"❌ {html.escape(str(exc))}"

        if error_msg is not None or final_status is None:
            await update.effective_message.reply_text(
                error_msg or "❌ Không thể đổi trạng thái dự án.",
                parse_mode=ParseMode.HTML,
            )
            return

        await update.effective_message.reply_text(
            f"✅ Dự án <b>{html.escape(project_id)}</b> → <b>{html.escape(final_status)}</b>",
            parse_mode=ParseMode.HTML,
        )

    async def cmd_pause_project(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await self._change_project_status(update, ctx, "PAUSED", "pause_project")

    async def cmd_resume_project(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await self._change_project_status(update, ctx, "ACTIVE", "resume_project")

    async def cmd_close_project(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await self._change_project_status(update, ctx, "CLOSING", "close_project")

    # ------------------------------------------------------------ Kèo ARMED / Vị thế / PnL
    async def cmd_armed(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate(update, "admin"):
            return
        args = ctx.args or []
        project_id = args[0].strip() if args else None

        async with session_scope(self.session_factory) as session:
            armed_list = await self.armed_manager.list_armed(session, project_id=project_id)
            rows = [
                (
                    s.id,
                    s.project_id or "-",
                    s.symbol,
                    s.side.upper(),
                    float(s.entry),
                    float(s.sl),
                    float(s.tp2),
                )
                for s in armed_list
            ]

        if not rows:
            await update.effective_message.reply_text("Hiện không có kèo ARMED nào.")
            return

        lines = ["<b>🎯 Danh sách kèo ARMED</b>"]
        for sid, pid, sym, side, entry, sl, tp2 in rows:
            lines.append(
                f"• #{sid} [{html.escape(pid)}] <b>{html.escape(sym)}</b> {side} — "
                f"E {fm.fmt_price(entry)} · SL {fm.fmt_price(sl)} · TP2 {fm.fmt_price(tp2)}"
            )
        await update.effective_message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

    async def cmd_positions(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate(update, "admin"):
            return
        args = ctx.args or []
        project_id = args[0].strip() if args else None

        async with session_scope(self.session_factory) as session:
            stmt = (
                select(Trade)
                .where(Trade.status.in_(ACTIVE_TRADE_STATUSES))
                .order_by(Trade.id.asc())
            )
            if project_id is not None:
                stmt = stmt.where(Trade.project_id == project_id)
            trades = list((await session.execute(stmt)).scalars().all())
            rows = [
                (
                    t.id,
                    t.project_id,
                    t.symbol,
                    t.side.upper(),
                    t.market_type,
                    t.status,
                    float(t.entry_price),
                    float(t.sl_price),
                    float(t.tp2_price),
                    float(t.filled_qty),
                )
                for t in trades
            ]

        if not rows:
            await update.effective_message.reply_text("Hiện không có vị thế nào đang mở.")
            return

        lines = ["<b>📌 Vị thế đang mở</b>"]
        for tid, pid, sym, side, mtype, status, entry, sl, tp2, qty in rows:
            lines.append(
                f"• #{tid} [{html.escape(pid)}] <b>{html.escape(sym)}</b> {side}/{mtype} "
                f"({status}) — qty={qty:.4g} · E {fm.fmt_price(entry)} · "
                f"SL {fm.fmt_price(sl)} · TP2 {fm.fmt_price(tp2)}"
            )
        await update.effective_message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

    async def cmd_pnl(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate(update, "admin"):
            return
        args = ctx.args or []
        project_id = args[0].strip() if args else None

        error_msg: Optional[str] = None
        summary_rows: list[tuple[str, int, float]] = []
        async with session_scope(self.session_factory) as session:
            if project_id is not None:
                proj = await get_project(session, project_id)
                if proj is None:
                    error_msg = f"❌ Không tìm thấy dự án <b>{html.escape(project_id)}</b>."
                else:
                    projects = [proj]
            else:
                projects = await list_projects(session)

            if error_msg is None:
                for p in projects:
                    stmt = select(Trade).where(
                        Trade.project_id == p.id,
                        Trade.status == "CLOSED",
                    )
                    closed = list((await session.execute(stmt)).scalars().all())
                    net_pnl = sum(float(t.net_pnl_usdt or 0.0) for t in closed)
                    summary_rows.append((p.id, len(closed), net_pnl))

        if error_msg is not None:
            await update.effective_message.reply_text(error_msg, parse_mode=ParseMode.HTML)
            return

        if not summary_rows:
            await update.effective_message.reply_text("Chưa có dự án nào để thống kê PnL.")
            return

        lines = ["<b>💰 Tổng hợp Net PnL (lệnh đã đóng)</b>"]
        total_trades = 0
        total_pnl = 0.0
        for pid, count, net_pnl in summary_rows:
            total_trades += count
            total_pnl += net_pnl
            lines.append(
                f"• <b>{html.escape(pid)}</b>: {count} lệnh · Net PnL: <b>{net_pnl:+,.2f} USDT</b>"
            )
        if len(summary_rows) > 1:
            lines.append(f"<b>Tổng cộng:</b> {total_trades} lệnh · <b>{total_pnl:+,.2f} USDT</b>")
        await update.effective_message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

    # ------------------------------------------------------------ /stop_all (2 bước)
    async def cmd_stop_all(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._gate(update, "admin"):
            return
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("🛑 Xác nhận DỪNG TẤT CẢ", callback_data="stopall:confirm"),
                    InlineKeyboardButton("Hủy", callback_data="stopall:cancel"),
                ]
            ]
        )
        await update.effective_message.reply_text(
            "⚠️ <b>CẢNH BÁO KHẨN CẤP (/stop_all)</b>\n"
            "Thao tác này sẽ tạm dừng (<code>PAUSED</code>) toàn bộ dự án đang <code>ACTIVE</code> "
            "và hủy (<code>CANCELLED</code>) toàn bộ kèo đang <code>ARMED</code>.\n"
            "Bấm nút bên dưới để xác nhận:",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )

    async def on_stop_all_callback(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        q = update.callback_query
        if q is None:
            return
        if not await self._gate(update, "admin"):
            await q.answer()
            return

        match = _STOPALL_CB_RE.match(q.data or "")
        await q.answer()
        if not match:
            return

        action = match.group(1)
        if action == "cancel":
            await _safe_edit_text(
                q.message,
                "✅ Đã hủy thao tác <code>/stop_all</code>. Hệ thống giữ nguyên trạng thái.",
                parse_mode=ParseMode.HTML,
            )
            return

        paused_count = 0
        cancelled_count = 0
        async with session_scope(self.session_factory) as session:
            active_projects = await list_projects(session, status="ACTIVE")
            for proj in active_projects:
                await set_project_status(session, proj.id, "PAUSED")
                paused_count += 1
            armed_signals = await self.armed_manager.list_armed(session)
            for sig in armed_signals:
                await self.armed_manager.cancel_armed(session, sig.id)
                cancelled_count += 1

        await _safe_edit_text(
            q.message,
            f"🛑 <b>ĐÃ DỪNG KHẨN CẤP</b>\n"
            f"• Dự án chuyển <code>PAUSED</code>: <b>{paused_count}</b>\n"
            f"• Kèo <code>ARMED</code> đã hủy: <b>{cancelled_count}</b>",
            parse_mode=ParseMode.HTML,
        )

    # ------------------------------------------------------------ Nút bấm kèo ARMED
    async def on_arm_callback(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        q = update.callback_query
        if q is None:
            return
        if not await self._gate(update, "admin"):
            await q.answer()
            return

        match = _ARM_CB_RE.match(q.data or "")
        await q.answer()
        if not match:
            return

        signal_id = int(match.group(1))
        action = match.group(2)

        result_text: str
        picker_markup: Optional[InlineKeyboardMarkup] = None
        async with session_scope(self.session_factory) as session:
            try:
                if action == "s":
                    active_projects = await list_projects(session, status="ACTIVE")
                    if not active_projects:
                        result_text = "❌ Không có dự án nào đang <code>ACTIVE</code> để gài kèo."
                    elif len(active_projects) == 1:
                        target_pid = active_projects[0].id
                        sig = await self.armed_manager.arm_signal(
                            session=session,
                            project_id=target_pid,
                            signal_id=signal_id,
                        )
                        result_text = (
                            f"✅ Đã gài <code>ARMED</code> kèo #{sig.id} "
                            f"(<b>{html.escape(sig.symbol)}</b> {sig.side.upper()}) "
                            f"vào dự án <b>{html.escape(target_pid)}</b>."
                        )
                    else:
                        rows = []
                        for p in active_projects:
                            cb = f"armp:{signal_id}:{p.id}"
                            if len(cb.encode("utf-8")) > 64:
                                continue
                            rows.append(
                                [
                                    InlineKeyboardButton(
                                        f"📁 {p.id} ({p.name})",
                                        callback_data=cb,
                                    )
                                ]
                            )
                        rows.append(
                            [
                                InlineKeyboardButton(
                                    "✖ Bỏ qua",
                                    callback_data=f"arm:{signal_id}:c",
                                )
                            ]
                        )
                        picker_markup = InlineKeyboardMarkup(rows)
                        existing_html = getattr(q.message, "text_html", None)
                        if not isinstance(existing_html, str) or not existing_html.strip():
                            raw_txt = getattr(q.message, "text", None)
                            existing_html = html.escape(raw_txt) if isinstance(raw_txt, str) and raw_txt.strip() else ""
                        prompt_line = f"👇 <b>Chọn dự án đích để gài kèo #{signal_id}:</b>"
                        if existing_html:
                            if prompt_line in existing_html:
                                result_text = existing_html
                            else:
                                result_text = f"{existing_html}\n\n{prompt_line}"
                        else:
                            result_text = prompt_line
                else:
                    rec = await session.get(SignalRecord, signal_id)
                    if rec is None:
                        raise ValueError(f"Signal not found: {signal_id}")
                    if rec.status == "NEW":
                        rec.status = "CANCELLED"
                        await session.flush()
                        result_text = (
                            f"🗑️ Đã bỏ qua kèo #{rec.id} "
                            f"(<b>{html.escape(rec.symbol)}</b> {rec.side.upper()}) → <code>CANCELLED</code>."
                        )
                    elif rec.status == "ARMED":
                        sig = await self.armed_manager.cancel_armed(
                            session=session,
                            signal_id=signal_id,
                        )
                        result_text = (
                            f"🗑️ Đã hủy kèo #{sig.id} "
                            f"(<b>{html.escape(sig.symbol)}</b> {sig.side.upper()}) → <code>CANCELLED</code>."
                        )
                    else:
                        result_text = (
                            f"ℹ️ Kèo #{rec.id} (<b>{html.escape(rec.symbol)}</b> {rec.side.upper()}) "
                            f"đang ở trạng thái <code>{html.escape(rec.status)}</code>."
                        )
            except ValueError as exc:
                result_text = f"❌ {html.escape(str(exc))}"

        if picker_markup is not None:
            await _safe_edit_text(
                q.message,
                result_text,
                parse_mode=ParseMode.HTML,
                reply_markup=picker_markup,
            )
        else:
            await _safe_edit_text(q.message, result_text, parse_mode=ParseMode.HTML)

    async def on_arm_pick_callback(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        q = update.callback_query
        if q is None:
            return
        if not await self._gate(update, "admin"):
            await q.answer()
            return

        match = _ARM_PICK_CB_RE.match(q.data or "")
        await q.answer()
        if not match:
            return

        signal_id = int(match.group(1))
        project_id = match.group(2)

        async with session_scope(self.session_factory) as session:
            try:
                sig = await self.armed_manager.arm_signal(
                    session=session,
                    project_id=project_id,
                    signal_id=signal_id,
                )
                result_text = (
                    f"✅ Đã gài <code>ARMED</code> kèo #{sig.id} "
                    f"(<b>{html.escape(sig.symbol)}</b> {sig.side.upper()}) "
                    f"vào dự án <b>{html.escape(project_id)}</b>."
                )
            except ValueError as exc:
                result_text = f"❌ {html.escape(str(exc))}"

        await _safe_edit_text(q.message, result_text, parse_mode=ParseMode.HTML)

    # ------------------------------------------------------------ Phát Thẻ Kèo Topic 2
    async def publish_signal_cards(
        self,
        bot,
        items: Sequence[Tuple[str, str, Signal]],
        *,
        allowed_timeframes: Optional[Sequence[str]] = None,
    ) -> List[int]:
        """Lọc kèo 4h SD, lưu SQLite chống trùng và gửi Thẻ Kèo vào Topic 2 sau khi đóng DB session."""
        if not self.settings.telegram_chat_id or not items:
            return []

        allowed_tf_set = set(allowed_timeframes) if allowed_timeframes is not None else None
        filtered: List[Tuple[str, str, Signal]] = []
        for symbol, tf, sig in items:
            if allowed_tf_set is not None and tf not in allowed_tf_set:
                continue
            if sig.engine != "SD":
                continue
            if symbol.upper() == "NIGHT/ADA":
                continue
            filtered.append((symbol, tf, sig))

        if not filtered:
            return []

        created: List[Tuple[int, str, str, Signal]] = []
        async with session_scope(self.session_factory) as session:
            for symbol, tf, sig in filtered:
                stmt = select(SignalRecord).where(
                    SignalRecord.symbol == symbol,
                    SignalRecord.timeframe == tf,
                    SignalRecord.side == sig.side,
                    SignalRecord.status.in_(("NEW", "ARMED")),
                )
                existing = list((await session.execute(stmt)).scalars().all())
                denom = max(abs(float(sig.entry)), 1e-9)
                if any(abs(float(rec.entry) - float(sig.entry)) / denom < 0.002 for rec in existing):
                    continue

                rec = SignalRecord(
                    project_id=None,
                    symbol=symbol,
                    timeframe=tf,
                    engine=sig.engine,
                    side=sig.side,
                    mode=sig.mode,
                    tp_mode=sig.tp_mode,
                    grade=sig.grade,
                    score=int(sig.score),
                    entry=float(sig.entry),
                    sl=float(sig.sl),
                    tp1=float(sig.tp1) if sig.tp1 is not None else None,
                    tp2=float(sig.tp2),
                    net_rr=float(sig.net_rr),
                    blended_rr=float(sig.blended_rr),
                    quality_multiplier=float(sig.quality_multiplier),
                    status="NEW",
                )
                session.add(rec)
                await session.flush()
                created.append((rec.id, symbol, tf, sig))

        thread_id = self.settings.telegram_topic_admin_id or None
        for sig_id, symbol, tf, sig in created:
            await bot.send_message(
                self.settings.telegram_chat_id,
                format_signal_card(sig_id, symbol, tf, sig),
                parse_mode=ParseMode.HTML,
                message_thread_id=thread_id,
                reply_markup=signal_card_keyboard(sig_id),
            )
        return [sig_id for sig_id, *_ in created]
