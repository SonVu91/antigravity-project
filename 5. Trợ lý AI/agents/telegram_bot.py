"""Telegram Bot Interface — Primary Control & Human-in-the-Loop Approval Channel."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import signal
import socket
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
from agents.skp_learner import ZaloFolderWatcher, learn_from_skp
from memory.db import get_memory_root

logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parent.parent
TMP_DIR = BASE_DIR / "tmp"


def get_machine_name() -> str:
    """Return friendly machine label from MACHINE_NAME env var or Windows hostname."""
    return os.getenv("MACHINE_NAME", "").strip() or socket.gethostname()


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
        self._reminder_task: Optional[asyncio.Task] = None
        self._zalo_watcher_task: Optional[asyncio.Task] = None
        self.zalo_folder_watcher = ZaloFolderWatcher(
            bridges=self.orchestrator.bridges,
            router=self.orchestrator.router,
            memory=self.orchestrator.memory,
            messenger=self.orchestrator.debate.messenger,
        )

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
            f"Xin chào! Tôi là Trợ lý AI Thiết kế Nội thất (AutoCAD + SketchUp + 3ds Max Chaos Corona) đang trực trên máy `{get_machine_name()}`.\n\n"
            "Các lệnh nhanh:\n"
            "• /status — Trạng thái máy đang trực, GPU/VRAM, LLM & 3 cầu nối 3D\n"
            "• /ping3d — Kiểm tra kết nối AutoCAD, SketchUp & 3ds Max\n"
            "• /stop_bot — Tắt bot từ xa trên máy hiện tại để chuyển ca sang máy khác (tránh 409 Conflict)\n"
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
        acad_info = bridges.get("autocad", {})
        su_info = bridges["sketchup"]
        mx_info = bridges["3dsmax"]

        acad_ver = acad_info.get("data", {}).get("version", "") if acad_info.get("ok") else ""
        su_ver = su_info.get("data", {}).get("version", "") if su_info.get("ok") else ""
        mx_release = mx_info.get("data", {}).get("max_release", "3ds Max") if mx_info.get("ok") else "3ds Max"
        mx_qt = mx_info.get("data", {}).get("qt_backend", "") if mx_info.get("ok") else ""

        acad_ok = f"🟢 Online ({acad_ver})" if acad_info.get("ok") else "🔴 Offline"
        su_ok = f"🟢 Online ({su_ver})" if su_info.get("ok") else "🔴 Offline"
        mx_ok = f"🟢 Online ({mx_release}{f' / {mx_qt}' if mx_qt else ''})" if mx_info.get("ok") else "🔴 Offline"
        mem_root = str(get_memory_root())
        await update.message.reply_text(
            f"📊 TRẠNG THÁI HỆ THỐNG\n"
            f"• Máy đang trực: `{get_machine_name()}`\n"
            f"• Kho bộ nhớ: `{mem_root}`\n"
            f"• GPU: {gpu['name']} ({gpu['total_vram_gb']}GB VRAM, đang dùng {gpu['used_pct']}%)\n"
            f"• LLM Route: {route['provider'].upper()} — `{route['model']}`\n"
            f"  ({route['reason']})\n"
            f"• AutoCAD (COM): {acad_ok}\n"
            f"• SketchUp (:8081): {su_ok}\n"
            f"• 3ds Max (:8082): {mx_ok}\n"
            f"• Skills đang bật: {len([s for s in self.orchestrator.registry.list_skills() if s.enabled])}"
        )

    async def cmd_stop_bot(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Gracefully stop the bot on the current machine so another machine can take over cleanly."""
        if not self._is_authorized(update):
            return
        machine = get_machine_name()
        await update.message.reply_text(
            f"🛑 Đang tắt bot trên máy `{machine}`...\n"
            "Sau khoảng 3 giây anh có thể bật bot trên máy khác mà không lo lỗi 409 Conflict."
        )

        async def _delayed_shutdown() -> None:
            await asyncio.sleep(1.2)
            try:
                await self.stop_polling()
            except Exception as exc:
                logger.warning("stop_polling during /stop_bot: %s", exc)
            try:
                os.kill(os.getpid(), signal.SIGINT)
            except Exception:
                os._exit(0)

        asyncio.create_task(_delayed_shutdown())

    async def cmd_ping3d(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        st = await self.orchestrator.bridges.status_all()
        ac = st.get("autocad", {})
        ac_msg = f"Online ({ac.get('data', {}).get('document_name', '')})" if ac.get("ok") else ac.get("error", "Offline")
        su_msg = st["sketchup"]["message"] if st["sketchup"]["ok"] else st["sketchup"]["error"]
        mx_msg = st["3dsmax"]["message"] if st["3dsmax"]["ok"] else st["3dsmax"]["error"]
        await update.message.reply_text(
            f"[{get_machine_name()}]\n"
            f"AutoCAD: {ac_msg}\n"
            f"SketchUp: {su_msg}\n"
            f"3ds Max: {mx_msg}"
        )

    async def cmd_cad_read(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        from bridges.autocad_bridge import get_active_document_summary
        res = get_active_document_summary()
        if not res.get("ok"):
            await update.message.reply_text(f"❌ Không đọc được AutoCAD: {res.get('error')}")
            return
        d = res["data"]
        await update.message.reply_text(
            f"📐 BẢN VẼ AUTOCAD ĐANG MỞ: `{d['document_name']}`\n"
            f"• Tổng đối tượng ModelSpace: {d['total_modelspace_entities']}\n"
            f"• Số Layer: {len(d['layers'])} ({', '.join(d['layers'][:12])})\n"
            f"• Block tiêu biểu: {', '.join(d['blocks'][:10]) or '(không có)'}\n"
            f"• Text/Phòng mẫu: {', '.join(d['texts'][:10]) or '(không có)'}"
        )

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
        chat_id = str(update.effective_chat.id) if update.effective_chat else None
        arg_path = " ".join(context.args or []).strip()
        target_dir = arg_path or os.getenv("PORTFOLIO_ARCHIVE_DIR", "").strip()
        if not target_dir:
            await update.message.reply_text("Hãy gửi kèm đường dẫn thư mục kho công trình, VD: `/learn_portfolio D:\\CongTrinh` hoặc dán thẳng đường dẫn vào nhóm!")
            return
        asyncio.create_task(
            self.orchestrator.portfolio.run_tier1_with_vision(
                target_dir,
                self.orchestrator.router,
                self.orchestrator.debate.messenger,
                chat_id,
                debate_engine=self.orchestrator.debate,
            )
        )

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
        if not safe_name.lower().endswith((".dxf", ".dwg", ".skp")):
            await update.message.reply_text("Hiện hỗ trợ file CAD `.dxf`/`.dwg` và file SketchUp `.skp`.")
            return
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        local_path = (TMP_DIR / safe_name).resolve()
        if not local_path.is_relative_to(TMP_DIR.resolve()):
            await update.message.reply_text("❌ Tên file không hợp lệ.")
            return
        tg_file = await doc.get_file()
        await tg_file.download_to_drive(str(local_path))

        if safe_name.lower().endswith(".skp"):
            chat_id = str(update.effective_chat.id) if update.effective_chat else None
            asyncio.create_task(
                learn_from_skp(
                    local_path,
                    bridges=self.orchestrator.bridges,
                    router=self.orchestrator.router,
                    memory=self.orchestrator.memory,
                    messenger=self.orchestrator.debate.messenger,
                    chat_id=chat_id,
                    source_label="Telegram",
                )
            )
            return

        try:
            res = await self.orchestrator.prepare_cad_blueprint(local_path, project_id=local_path.stem)
            aid = res["approval_id"]
            audit = res["audit"]
            kb = InlineKeyboardMarkup(
                [[InlineKeyboardButton("✅ Dựng vào SketchUp", callback_data=f"approve_bp:{aid}")]]
            )
            caption = (
                f"📐 Blueprint CAD `{safe_name}`\n"
                f"• Tường: {len(res['layout']['walls'])} | Đồ: {len(res['layout']['items'])}\n"
                f"• Kiểm định chuẩn: {audit['summary']}"
            )
            with open(res["blueprint_image_path"], "rb") as img:
                await update.message.reply_photo(photo=img, caption=caption, reply_markup=kb)
            chat_id = str(update.effective_chat.id) if update.effective_chat else None
            await self._mai_audit_3d_stage(
                stage_name=f"Mặt bằng CAD `{safe_name}`",
                layout_data=res["layout"],
                audit_data=audit,
                chat_id=chat_id,
            )
        except Exception as exc:
            await update.message.reply_text(f"❌ Lỗi đọc file CAD: {exc}")

    async def on_voice(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        voice = update.message.voice or update.message.audio
        if not voice:
            return
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        local_audio = TMP_DIR / f"voice_{voice.file_unique_id}.ogg"
        tg_file = await voice.get_file()
        await tg_file.download_to_drive(str(local_audio))
        try:
            transcript = await self.orchestrator.router.transcribe_audio_groq(local_audio, language="vi")
            await update.message.reply_text(f"🎙️ Em nghe được: \"{transcript}\"")
            await self._process_natural_text(update, transcript, source="voice_note")
        except Exception as exc:
            await update.message.reply_text(f"❌ Lỗi nhận diện giọng nói: {exc}")

    async def on_photo(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message or not update.message.photo:
            return
        photo = update.message.photo[-1]
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        local_img = TMP_DIR / f"ref_{photo.file_unique_id}.jpg"
        tg_file = await photo.get_file()
        await tg_file.download_to_drive(str(local_img))
        caption = (update.message.caption or "Phân tích ảnh mẫu nội thất này: phong cách, bảng vật liệu, tỷ lệ chia cánh/vách và đề xuất thông số dựng SketchUp.").strip()
        cap_low = caption.lower()
        if any(k in cap_low for k in ("bổ kỹ thuật", "bản vẽ bổ", "chốt phương án", "chia khoang", "lên phương án", "cad")):
            chat_id = str(update.effective_chat.id) if update.effective_chat else None
            await update.message.reply_text("📐 Em MỘC đang đọc ảnh phương án CAD & lập Bản vẽ Bổ Kỹ thuật 4 hình chiếu...")
            res = await self.orchestrator.prepare_shop_drawing(caption, image_paths=[str(local_img)])
            await self._deliver_shop_drawing(update, res, chat_id)
            return
        try:
            analysis = await self.orchestrator.router.chat_text(
                agent_name="vision_qa",
                system_prompt=(
                    "Bạn là MỘC — Chuyên gia phân tích ảnh mẫu thiết kế nội thất (SketchUp + 3ds Max Chaos Corona). "
                    "Trích xuất ngắn gọn bằng tiếng Việt: (1) Phong cách & bảng màu, (2) Mã/nhóm vật liệu gợi ý (An Cường, đá, nan gỗ...), "
                    "(3) Tỷ lệ chia khoang/cánh/vách ốp để dựng SketchUp, (4) Đồ rời cần tìm từ thư viện .max."
                ),
                user_prompt=caption,
                image_paths=[str(local_img)],
            )
            self.orchestrator.memory.add_note(
                content=f"[Ảnh mẫu {local_img.name}] {analysis[:400]}",
                source="telegram",
            )
            await update.message.reply_text(f"🖼️ Phân tích ảnh mẫu:\n\n{analysis}")
        except Exception as exc:
            await update.message.reply_text(f"❌ Lỗi phân tích ảnh mẫu: {exc}")

    async def _process_natural_text(self, update: Update, txt: str, source: str = "telegram") -> None:
        if not update.message:
            return
        intent = self.orchestrator.detect_autonomous_intent(txt)
        chat_id = str(update.effective_chat.id) if update.effective_chat else None

        if intent == "boss_lock":
            res = self.orchestrator.debate.apply_boss_decisions(txt)
            await update.message.reply_text(
                f"🔒 Đã chốt & lưu vào quy tắc #{res['rule_id']} "
                f"(cập nhật chuẩn: {', '.join(res['updated_standards']) or 'quy tắc chung'}, "
                f"đã khóa {res['locked_open_decisions']} mục mở)."
            )
            return

        if intent == "learn_portfolio":
            folder = self.orchestrator.extract_windows_path(txt)
            if not folder or not Path(folder).exists():
                await update.message.reply_text(
                    f"❌ Không tìm thấy thư mục hợp lệ trên máy PC (hoặc bị chặn bảo mật hệ thống). "
                    "Hãy kiểm tra lại đúng đường dẫn Windows, VD: `D:\\CongTrinhDaLam`."
                )
                return
            asyncio.create_task(
                self.orchestrator.portfolio.run_tier1_with_vision(
                    folder,
                    self.orchestrator.router,
                    self.orchestrator.debate.messenger,
                    chat_id,
                    debate_engine=self.orchestrator.debate,
                )
            )
            return

        if intent == "study_debate":
            urls = re.findall(r"https?://\S+", txt)
            topic = re.sub(r"https?://\S+", "", txt).strip()
            sid = self.orchestrator.memory.enqueue_study_topic(topic, urls)
            await update.message.reply_text(
                f"🚀 Nhận lệnh tự học #{sid}: \"{topic}\". Em MỘC và MAI bắt đầu tự tìm nguồn & chấm chéo đến 100/100 ngay!"
            )
            asyncio.create_task(self.orchestrator.debate.process_queue(chat_id=chat_id))
            return

        if intent == "create_skill":
            await update.message.reply_text("🧩 Em MỘC đang tự thiết kế Skill mới & kiểm tra bảo mật tĩnh...")
            res = await self.orchestrator.synthesize_skill_from_nl(txt)
            if not res.get("ok"):
                await update.message.reply_text(f"🛡️ Bị chặn bảo mật: {res.get('violations') or res.get('message')}")
                return
            aid = res["approval_id"]
            sname = res["skill_name"]
            kb = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("✅ Kích hoạt", callback_data=f"enable_skill:{aid}"),
                        InlineKeyboardButton("👀 Xem code", callback_data=f"view_skill:{sname}"),
                        InlineKeyboardButton("❌ Hủy", callback_data=f"cancel_skill:{sname}"),
                    ]
                ]
            )
            await update.message.reply_text(f"🧩 {res['message']}", reply_markup=kb)
            return

        if intent == "shop_drawing":
            await update.message.reply_text("📐 Em MỘC đang lập Bản vẽ Bổ Kỹ thuật 4 hình chiếu (Mặt đứng, Mặt cắt A-A/B-B, Mặt bằng, Bảng phụ kiện)...")
            res = await self.orchestrator.prepare_shop_drawing(txt)
            await self._deliver_shop_drawing(update, res, chat_id)
            return

        if intent == "build_3d":
            res = await self.orchestrator.prepare_nl_3d_blueprint(txt)
            aid = res["approval_id"]
            audit = res["audit"]
            kb = InlineKeyboardMarkup(
                [[InlineKeyboardButton("✅ Dựng vào SketchUp", callback_data=f"approve_bp:{aid}")]]
            )
            caption = (
                f"📐 Kế hoạch dựng 3D ({len(res['layout']['items'])} món)\n"
                f"• Kiểm định chuẩn VN: {audit['summary']}"
            )
            with open(res["blueprint_image_path"], "rb") as img:
                await update.message.reply_photo(photo=img, caption=caption, reply_markup=kb)
            await self._mai_audit_3d_stage(
                stage_name=f"Ý tưởng dựng 3D: {txt[:80]}",
                layout_data=res["layout"],
                audit_data=audit,
                chat_id=chat_id,
            )
            return

        persona = self.orchestrator.detect_addressed_persona(txt)
        if persona == "critic":
            reply = await self.orchestrator.handle_critic_message(txt, chat_id=chat_id or "default")
            await self.orchestrator.debate.messenger.send_message("critic", reply, chat_id)
            return

        result = await self.orchestrator.handle_message(txt, source=source, chat_id=chat_id or "default")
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
        await self._safe_reply(update, result["reply"] + extra, reply_markup=reply_markup)

        if persona == "both":
            critic_reply = await self.orchestrator.handle_critic_message(
                f"Sếp vừa nhắn với cả 2 em: '{txt}'. MỘC vừa trả lời: '{result['reply'][:300]}'. Em MAI hãy xác nhận ngắn vai trò kiểm chéo của mình.",
                chat_id=chat_id or "default",
            )
            await self.orchestrator.debate.messenger.send_message("critic", critic_reply, chat_id)

    async def _safe_reply(self, update: Update, text: str, reply_markup=None) -> None:
        """Split long replies into <=3800-char chunks so Telegram never rejects with 400 Bad Request."""
        if not update.message:
            return
        clean = (text or "").strip() or "(Đã xử lý xong)"
        chunks = [clean[i : i + 3800] for i in range(0, len(clean), 3800)]
        for idx, chunk in enumerate(chunks):
            kb = reply_markup if idx == len(chunks) - 1 else None
            await update.message.reply_text(chunk, reply_markup=kb)

    async def on_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message or not update.message.text:
            return
        await self._process_natural_text(update, update.message.text.strip(), source="telegram")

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
            chat_id = str(update.effective_chat.id) if update.effective_chat else None
            if res.get("ok"):
                await query.message.reply_text(f"✅ Em MỘC đã dựng xong vào SketchUp 2023: {res.get('message')}")
                vp = TMP_DIR / f"postbuild_{aid}.png"
                cap = await self.orchestrator.bridges.capture_viewport("sketchup", str(vp))
                if cap.ok and vp.exists():
                    await self.orchestrator.debate.messenger.send_photo(
                        vp,
                        f"🧐 Em MAI đã kiểm tra nghiệm thu ảnh viewport sau khi MỘC dựng vào SketchUp ({res.get('message')}). Anh kiểm tra tỷ lệ & bấm Ctrl+Z nếu cần hoàn tác ạ.",
                        chat_id,
                    )
            else:
                await query.message.reply_text(f"❌ Không dựng được vào SketchUp: {res.get('error')}")
        elif action == "approve_shop":
            res = await self.orchestrator.execute_approved_shop_drawing(aid)
            chat_id = str(update.effective_chat.id) if update.effective_chat else None
            if res.get("ok"):
                await query.message.reply_text(f"✅ Em MỘC đã dựng xong toàn bộ các khoang theo Bản vẽ Bổ Kỹ thuật vào SketchUp 2023 ({res.get('message')}).")
                vp = TMP_DIR / f"postshop_{aid}.png"
                cap = await self.orchestrator.bridges.capture_viewport("sketchup", str(vp))
                if cap.ok and vp.exists():
                    await self.orchestrator.debate.messenger.send_photo(
                        vp,
                        f"🧐 Em MAI đã chụp viewport nghiệm thu sau khi MỘC dựng từ Bản vẽ Bổ Kỹ thuật ({res.get('message')}). Bấm Ctrl+Z 1 lần nếu cần hoàn tác ạ.",
                        chat_id,
                    )
            else:
                await query.message.reply_text(f"❌ Lỗi dựng SketchUp: {res.get('error')}")
        elif action == "enable_skill":
            rec = self.orchestrator.memory.get_approval(aid)
            if rec:
                sname = rec["payload"]["skill_name"]
                self.orchestrator.registry.set_enabled(sname, True)
                self.orchestrator.memory.update_approval_status(aid, "approved")
                await query.edit_message_text(f"✅ Đã kích hoạt & hot-reload Skill `{sname}`!")
        elif action == "view_skill":
            try:
                code = self.orchestrator.registry.get_skill_code(aid)
                await query.message.reply_text(f"```python\n{code[:3500]}\n```")
            except Exception as exc:
                await query.message.reply_text(f"❌ {exc}")
        elif action == "cancel_skill":
            self.orchestrator.registry.delete_skill(aid)
            await query.edit_message_text(f"🗑️ Đã hủy và xóa bản nháp Skill `{aid}`.")

    async def _deliver_shop_drawing(self, update: Update, res: dict, chat_id: Optional[str]) -> None:
        aid = res["approval_id"]
        math_info = res["math"]
        spec = res["spec"]
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("✅ Chốt & Dựng SketchUp 3D", callback_data=f"approve_shop:{aid}")]]
        )
        caption = (
            f"📐 {spec['title']}\n"
            f"• Cộng dồn: {math_info.get('width_equation')} mm ({'✅ ĐẠT' if math_info.get('ok') else '⚠️ LỆCH'})\n"
            f"• Tổng số khoang: {len(spec['modules'])}"
        )
        with open(res["png_path"], "rb") as img:
            await update.message.reply_photo(photo=img, caption=caption[:1000], reply_markup=kb)
        if res.get("pdf_path") and Path(res["pdf_path"]).exists():
            await self.orchestrator.debate.messenger.send_pdf(
                Path(res["pdf_path"]), f"📄 File PDF Bản vẽ Bổ Kỹ thuật: {spec['title']}", chat_id
            )
        mai_msg = (
            f"🧐 Em MAI đã kiểm toán cộng dồn Bản vẽ Bổ Kỹ thuật `{spec['title']}`: "
            f"{math_info.get('width_equation')} mm ({'ĐẠT <= 1.0mm' if math_info.get('ok') else '; '.join(math_info.get('errors', []))}).\n"
            "• Các mục mở giữ nguyên chờ anh chốt: " + (" • ".join(spec.get("open_decisions", [])) or "(đã đủ thông số)")
        )
        await self.orchestrator.debate.messenger.send_message("critic", mai_msg, chat_id)

    async def _mai_audit_3d_stage(
        self,
        stage_name: str,
        layout_data: dict,
        audit_data: dict,
        chat_id: Optional[str],
    ) -> None:
        """MAI performs a mandatory CNC & ergonomics check at every 3D design stage."""
        from agents.cnc_auditor import CabinetStackupInput, audit_cabinet_stackup

        findings: list[str] = []
        for iss in audit_data.get("issues", []):
            findings.append(f"❌ {iss.get('message')}")

        for item in layout_data.get("items", []):
            cat = (item.get("category") or "").lower()
            dims = item.get("dimensions_mm", {})
            if cat in ("kitchen_cabinet", "wardrobe", "tv_console") and dims:
                w = float(dims.get("width", 1200))
                d = float(dims.get("depth", 600))
                h = float(dims.get("height", 820))
                st = audit_cabinet_stackup(
                    CabinetStackupInput(
                        overall_width_mm=w,
                        overall_depth_mm=d,
                        overall_height_mm=h,
                        door_count=max(round(w / 480), 2),
                        category=cat,
                    )
                )
                for err in st["errors"]:
                    findings.append(f"❌ CNC ({item.get('item_id')}): {err}")
                for warn in st["warnings"]:
                    findings.append(f"⚠️ CNC ({item.get('item_id')}): {warn}")

        if findings:
            msg = f"🧐 Em MAI kiểm định khâu [{stage_name}] — PHÁT HIỆN {len(findings)} LỖI/LƯU Ý TRƯỚC KHI DỰNG:\n" + "\n".join(findings[:10])
        else:
            msg = f"🧐 Em MAI đã kiểm định khâu [{stage_name}]: Đạt công thái học & cộng dồn CNC <= 1.0mm. Anh có thể bấm nút dựng vào SketchUp ạ!"
        await self.orchestrator.debate.messenger.send_message("critic", msg, chat_id)

    async def _task_reminder_loop(self) -> None:
        """Periodically remind about open tasks in the group every 4 hours."""
        while True:
            await asyncio.sleep(4 * 3600)
            try:
                tasks = self.orchestrator.memory.list_tasks("open")
                if tasks:
                    lines = "\n".join(f"• #{t['id']}: {t['summary']}" for t in tasks[:8])
                    await self.orchestrator.debate.messenger.send_message(
                        "maker", f"⏰ Nhắc việc định kỳ — hiện có {len(tasks)} đầu việc đang mở:\n{lines}"
                    )
            except Exception:
                continue

    async def start_polling(self) -> None:
        if not self.is_configured():
            logger.info("TELEGRAM_BOT_TOKEN chưa được cấu hình — chạy ở chế độ FastAPI Local Only.")
            return
        self.app = Application.builder().token(self.token).build()
        self.app.add_handler(CommandHandler(["start", "help"], self.cmd_start))
        self.app.add_handler(CommandHandler("status", self.cmd_status))
        self.app.add_handler(CommandHandler("stop_bot", self.cmd_stop_bot))
        self.app.add_handler(CommandHandler("ping3d", self.cmd_ping3d))
        self.app.add_handler(CommandHandler("cad_read", self.cmd_cad_read))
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
        self.app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, self.on_voice))
        self.app.add_handler(MessageHandler(filters.PHOTO, self.on_photo))
        self.app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.on_text))
        self.app.add_handler(CallbackQueryHandler(self.on_callback))

        await self.app.initialize()
        await self.app.start()
        await self.app.updater.start_polling(drop_pending_updates=True)
        self._reminder_task = asyncio.create_task(self._task_reminder_loop())
        self._zalo_watcher_task = asyncio.create_task(self.zalo_folder_watcher.run_forever())
        logger.info("Telegram Bot started polling + Zalo Received Files watcher.")

    async def stop_polling(self) -> None:
        if self._reminder_task:
            self._reminder_task.cancel()
            self._reminder_task = None
        if self._zalo_watcher_task:
            self._zalo_watcher_task.cancel()
            self._zalo_watcher_task = None
        if self.app:
            await self.app.updater.stop()
            await self.app.stop()
            await self.app.shutdown()
            self.app = None
