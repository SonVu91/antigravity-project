"""Telegram Bot Interface — Primary Control & Human-in-the-Loop Approval Channel."""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from agents.orchestrator import Orchestrator

logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parent.parent
TMP_DIR = BASE_DIR / "tmp"


def _parse_allowed_ids() -> set[int]:
    raw = os.getenv("TELEGRAM_ALLOWED_USER_IDS", "")
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            ids.add(int(part))
    return ids


class InteriorTelegramBot:
    def __init__(self, orchestrator: Orchestrator) -> None:
        self.orchestrator = orchestrator
        self.token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        self.allowed_ids = _parse_allowed_ids()
        self.app: Optional[Application] = None

    def is_configured(self) -> bool:
        return bool(self.token)

    def _is_authorized(self, update: Update) -> bool:
        """Fail-closed authorization: deny all requests if TELEGRAM_ALLOWED_USER_IDS is empty."""
        if not self.allowed_ids:
            return False
        uid = update.effective_user.id if update.effective_user else None
        cid = update.effective_chat.id if update.effective_chat else None
        return (uid in self.allowed_ids) or (cid in self.allowed_ids)

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed_ids and update.message and update.effective_user:
            await update.message.reply_text(
                f"🔒 Bot đang ở chế độ khóa bảo mật (chưa cấu hình TELEGRAM_ALLOWED_USER_IDS trong .env).\n"
                f"User ID của bạn: `{update.effective_user.id}`\n"
                f"Chat ID hiện tại: `{update.effective_chat.id if update.effective_chat else ''}`\n"
                "Hãy dán ID này vào `TELEGRAM_ALLOWED_USER_IDS` trong file `.env` rồi khởi động lại."
            )
            return
        if not self._is_authorized(update):
            return
        await update.message.reply_text(
            "Xin chào! Tôi là Trợ lý AI Thiết kế Nội thất (SketchUp 2023 + 3ds Max 2023 Chaos Corona).\n\n"
            "Các lệnh nhanh:\n"
            "• /status — Trạng thái GPU/VRAM, LLM & 2 cầu nối 3D\n"
            "• /ping3d — Kiểm tra kết nối SketchUp & 3ds Max\n"
            "• /testbox_su [W] [D] [H] — Dựng khối test (mm) trong SketchUp\n"
            "• /testbox_max [W] [D] [H] — Dựng khối test (mm) trong 3ds Max\n"
            "• /massing — Đọc khối thô đang chọn trong SketchUp & duyệt sơ đồ\n"
            "• /tasks — Danh sách nhắc việc đang mở\n"
            "• /memory — Xem quy tắc cá nhân AI đã học\n"
            "• /skills — Quản lý chức năng (Plugin/Skill) AI tự tạo\n"
            "• /learn_portfolio — Quét Tầng 1 kho công trình cũ (CAD + Ảnh)\n"
            "• /study_add <chủ đề> [link YouTube] — Thêm chủ đề vào Hàng đợi Tự học 2 Bot (100/100)\n"
            "• /study_start | /study_pause | /study_queue — Điều khiển 2 Bot Maker–Critic chạy liên tục\n"
            "• Nhắn 'Chốt ...' trong nhóm để khóa các mục mở vào chuẩn SketchUp/3ds Max!"
        )

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        llm = await self.orchestrator.router.get_runtime_status()
        bridges = await self.orchestrator.bridges.status_all()
        gpu = llm["gpu"]
        route = llm["active_route"]
        su_ok = "🟢 Online" if bridges["sketchup"]["ok"] else "🔴 Offline"
        mx_ok = "🟢 Online" if bridges["3dsmax"]["ok"] else "🔴 Offline"
        await update.message.reply_text(
            f"📊 TRẠNG THÁI HỆ THỐNG\n"
            f"• GPU: {gpu['name']} ({gpu['total_vram_gb']}GB VRAM, đang dùng {gpu['used_pct']}%)\n"
            f"• LLM Route: {route['provider'].upper()} — `{route['model']}`\n"
            f"  ({route['reason']})\n"
            f"• SketchUp 2023 (:8081): {su_ok}\n"
            f"• 3ds Max 2023 (:8082): {mx_ok}\n"
            f"• Skills đang bật: {len([s for s in self.orchestrator.registry.list_skills() if s.enabled])}"
        )

    async def cmd_ping3d(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        st = await self.orchestrator.bridges.status_all()
        su_msg = st["sketchup"]["message"] if st["sketchup"]["ok"] else st["sketchup"]["error"]
        mx_msg = st["3dsmax"]["message"] if st["3dsmax"]["ok"] else st["3dsmax"]["error"]
        await update.message.reply_text(f"SketchUp 2023: {su_msg}\n3ds Max 2023: {mx_msg}")

    async def _run_testbox(self, update: Update, context: ContextTypes.DEFAULT_TYPE, bridge: str) -> None:
        if not self._is_authorized(update):
            return
        args = context.args or []
        w = float(args[0]) if len(args) > 0 else 1200.0
        d = float(args[1]) if len(args) > 1 else 600.0
        h = float(args[2]) if len(args) > 2 else 810.0
        res = await self.orchestrator.bridges.create_box(bridge, w, d, h)  # type: ignore[arg-type]
        if res.ok:
            await update.message.reply_text(
                f"✅ Đã dựng khối {int(w)}x{int(d)}x{int(h)} mm trong {bridge} ({res.message}). "
                "Bạn có thể bấm Ctrl+Z 1 lần để hoàn tác."
            )
        else:
            await update.message.reply_text(f"❌ Lỗi {bridge}: {res.error}")

    async def cmd_testbox_su(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._run_testbox(update, context, "sketchup")

    async def cmd_testbox_max(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._run_testbox(update, context, "3dsmax")

    async def cmd_massing(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        res = await self.orchestrator.prepare_massing_blueprint()
        if not res.get("ok"):
            await update.message.reply_text(f"❌ {res.get('error')}")
            return
        aid = res["approval_id"]
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("✅ Dựng vào SketchUp", callback_data=f"approve_bp:{aid}")]]
        )
        with open(res["blueprint_image_path"], "rb") as img:
            await update.message.reply_photo(
                photo=img,
                caption=f"📐 Sơ đồ từ khối thô SketchUp ({len(res['layout']['items'])} món). Duyệt để chi tiết hóa?",
                reply_markup=kb,
            )

    async def cmd_tasks(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        tasks = self.orchestrator.memory.list_tasks("open")
        if not tasks:
            await update.message.reply_text("🎉 Hiện không có nhắc việc nào đang mở.")
            return
        lines = [f"#{t['id']} — {t['summary']}" + (f" (Hạn: {t['due_at']})" if t.get("due_at") else "") for t in tasks[:15]]
        await update.message.reply_text("📋 NHẮC VIỆC ĐANG MỞ:\n" + "\n".join(lines))

    async def cmd_memory(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        rules = self.orchestrator.memory.list_user_rules(active_only=False)
        if not rules:
            await update.message.reply_text("🧠 Chưa có quy tắc cá nhân nào được lưu.")
            return
        lines = [f"#{r['id']} [{'ON' if r['active'] else 'OFF'}][{r['scope']}] {r['content']}" for r in rules[:15]]
        await update.message.reply_text("🧠 BỘ NHỚ QUY TẮC CÁ NHÂN:\n" + "\n".join(lines))

    async def cmd_skills(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        skills = self.orchestrator.registry.list_skills()
        if not skills:
            await update.message.reply_text("🧩 Chưa có Skill tự tạo nào trong `skills/custom/`.")
            return
        lines = [f"• {s.name} ({s.skill_type}) — {'✅ Bật' if s.enabled else '⏸ Tắt'}: {s.description}" for s in skills]
        await update.message.reply_text("🧩 DANH SÁCH CUSTOM SKILLS:\n" + "\n".join(lines))

    async def cmd_learn_portfolio(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        res = self.orchestrator.portfolio.run_tier1_scan()
        await update.message.reply_text(f"📚 Kết quả quét Tầng 1 kho công trình:\n{res['summary']}")

    async def cmd_study_add(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        args = context.args or []
        if not args:
            await update.message.reply_text("Cách dùng: /study_add <chủ đề> [link YouTube]")
            return
        urls = [a for a in args if a.startswith("http")]
        topic = " ".join(a for a in args if not a.startswith("http")).strip() or "Nghiên cứu YouTube"
        sid = self.orchestrator.memory.enqueue_study_topic(topic, urls)
        await update.message.reply_text(f"📥 Đã thêm chủ đề #{sid} vào Hàng đợi Tự học: '{topic}' ({len(urls)} link).")

    async def cmd_study_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        chat_id = str(update.effective_chat.id) if update.effective_chat else None
        await update.message.reply_text("🚀 Bắt đầu chạy Hàng đợi Tự học 2 Bot Maker–Critic (0đ, chấm đến 100/100)...")
        results = await self.orchestrator.debate.process_queue(chat_id=chat_id)
        await update.message.reply_text(f"🏁 Đã hoàn tất {len(results)} chủ đề trong hàng đợi.")

    async def cmd_study_pause(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        self.orchestrator.debate.pause()
        await update.message.reply_text("⏸ Đã tạm dừng Hàng đợi Tự học 2 Bot.")

    async def cmd_study_queue(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        items = self.orchestrator.memory.list_study_queue()
        if not items:
            await update.message.reply_text("📭 Hàng đợi Tự học đang trống. Dùng `/study_add <chủ đề>` để thêm.")
            return
        lines = [f"#{i['id']} [{i['status']}] {i['topic']} (Vòng {i['current_round']}, Điểm {i['last_score']}/100)" for i in items[-15:]]
        await update.message.reply_text("📚 HÀNG ĐỢI TỰ HỌC 2 BOT:\n" + "\n".join(lines))

    async def on_document(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message.document:
            return
        doc = update.message.document
        if doc.file_size and doc.file_size > 25 * 1024 * 1024:
            await update.message.reply_text("❌ File vượt quá giới hạn bảo mật 25MB.")
            return
        raw_name = Path(doc.file_name or "upload.dxf").name
        safe_name = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in raw_name)
        if not safe_name.lower().endswith((".dxf", ".dwg")):
            await update.message.reply_text("Hiện hỗ trợ file CAD `.dxf` hoặc `.dwg`.")
            return
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        local_path = (TMP_DIR / safe_name).resolve()
        if not local_path.is_relative_to(TMP_DIR.resolve()):
            await update.message.reply_text("❌ Tên file không hợp lệ.")
            return
        tg_file = await doc.get_file()
        await tg_file.download_to_drive(str(local_path))

        try:
            res = await self.orchestrator.prepare_cad_blueprint(local_path, project_id=local_path.stem)
            aid = res["approval_id"]
            audit = res["audit"]
            kb = InlineKeyboardMarkup(
                [[InlineKeyboardButton("✅ Dựng vào SketchUp", callback_data=f"approve_bp:{aid}")]]
            )
            caption = (
                f"📐 Blueprint CAD `{fname}`\n"
                f"• Tường: {len(res['layout']['walls'])} | Đồ: {len(res['layout']['items'])}\n"
                f"• Kiểm định chuẩn: {audit['summary']}"
            )
            with open(res["blueprint_image_path"], "rb") as img:
                await update.message.reply_photo(photo=img, caption=caption, reply_markup=kb)
        except Exception as exc:
            await update.message.reply_text(f"❌ Lỗi đọc file CAD: {exc}")

    async def on_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message or not update.message.text:
            return
        txt = update.message.text.strip()
        if txt.lower().startswith("chốt "):
            res = self.orchestrator.debate.apply_boss_decisions(txt)
            await update.message.reply_text(
                f"🔒 Đã chốt & lưu vào quy tắc #{res['rule_id']} "
                f"(cập nhật chuẩn: {', '.join(res['updated_standards']) or 'quy tắc chung'}, "
                f"đã khóa {res['locked_open_decisions']} mục mở)."
            )
            return
        result = await self.orchestrator.handle_message(txt, source="telegram")
        reply_markup = None
        extra = ""
        if result.get("rule_proposal"):
            rp = result["rule_proposal"]
            extra = f"\n\n💡 Phát hiện quy tắc cá nhân mới ([{rp['scope']}]) — bạn có muốn lưu không?"
            reply_markup = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("✅ Lưu quy tắc", callback_data=f"approve_rule:{rp['approval_id']}"),
                        InlineKeyboardButton("❌ Bỏ qua", callback_data=f"reject_rule:{rp['approval_id']}"),
                    ]
                ]
            )
        await update.message.reply_text(result["reply"] + extra, reply_markup=reply_markup)

    async def on_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query or not self._is_authorized(update):
            return
        await query.answer()
        action, _, aid = (query.data or "").partition(":")

        if action == "approve_rule":
            rec = self.orchestrator.memory.get_approval(aid)
            if rec:
                p = rec["payload"]
                rid = self.orchestrator.memory.add_user_rule(p["title"], p["content"], scope=p["scope"])
                self.orchestrator.memory.update_approval_status(aid, "approved")
                await query.edit_message_text(f"✅ Đã lưu quy tắc #{rid} vào Bộ nhớ dài hạn (/memory).")
        elif action == "reject_rule":
            self.orchestrator.memory.update_approval_status(aid, "rejected")
            await query.edit_message_text("👌 Đã bỏ qua, không lưu quy tắc.")
        elif action == "approve_bp":
            res = await self.orchestrator.execute_approved_blueprint(aid)
            if res.get("ok"):
                await query.message.reply_text(f"✅ Đã dựng vào SketchUp 2023: {res.get('message')}")
            else:
                await query.message.reply_text(f"❌ Không dựng được vào SketchUp: {res.get('error')}")
        elif action == "enable_skill":
            rec = self.orchestrator.memory.get_approval(aid)
            if rec:
                sname = rec["payload"]["skill_name"]
                self.orchestrator.registry.set_enabled(sname, True)
                self.orchestrator.memory.update_approval_status(aid, "approved")
                await query.edit_message_text(f"✅ Đã kích hoạt & hot-reload Skill `{sname}`!")

    async def start_polling(self) -> None:
        if not self.is_configured():
            logger.info("TELEGRAM_BOT_TOKEN chưa được cấu hình — chạy ở chế độ FastAPI Local Only.")
            return
        self.app = Application.builder().token(self.token).build()
        self.app.add_handler(CommandHandler(["start", "help"], self.cmd_start))
        self.app.add_handler(CommandHandler("status", self.cmd_status))
        self.app.add_handler(CommandHandler("ping3d", self.cmd_ping3d))
        self.app.add_handler(CommandHandler("testbox_su", self.cmd_testbox_su))
        self.app.add_handler(CommandHandler("testbox_max", self.cmd_testbox_max))
        self.app.add_handler(CommandHandler("massing", self.cmd_massing))
        self.app.add_handler(CommandHandler("tasks", self.cmd_tasks))
        self.app.add_handler(CommandHandler("memory", self.cmd_memory))
        self.app.add_handler(CommandHandler("skills", self.cmd_skills))
        self.app.add_handler(CommandHandler("learn_portfolio", self.cmd_learn_portfolio))
        self.app.add_handler(CommandHandler("study_add", self.cmd_study_add))
        self.app.add_handler(CommandHandler("study_start", self.cmd_study_start))
        self.app.add_handler(CommandHandler("study_pause", self.cmd_study_pause))
        self.app.add_handler(CommandHandler("study_queue", self.cmd_study_queue))
        self.app.add_handler(MessageHandler(filters.Document.ALL, self.on_document))
        self.app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.on_text))
        self.app.add_handler(CallbackQueryHandler(self.on_callback))

        await self.app.initialize()
        await self.app.start()
        await self.app.updater.start_polling(drop_pending_updates=True)
        logger.info("Telegram Bot started polling.")

    async def stop_polling(self) -> None:
        if self.app:
            await self.app.updater.stop()
            await self.app.stop()
            await self.app.shutdown()
            self.app = None
