"""Telegram Bot Interface — Primary Control & Human-in-the-Loop Approval Channel."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import signal
import socket
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from pathlib import Path
from typing import Any, AsyncIterator, Optional

from telegram import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from agents.orchestrator import Orchestrator
from agents.skp_learner import ZaloFolderWatcher, index_skp_directory, learn_from_skp
from agents.vi_intent import VI_COMMAND_CATALOG, format_vietnamese_command_guide
from memory.db import get_memory_root, get_standards_docs_dir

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
        self.supervisor_app: Optional[Application] = None
        self._reminder_task: Optional[asyncio.Task] = None
        self._zalo_watcher_task: Optional[asyncio.Task] = None
        self._autopilot_task: Optional[asyncio.Task] = None
        self._pending_vi_intents: dict[str, dict[str, Any]] = {}
        self.zalo_folder_watcher = ZaloFolderWatcher(
            bridges=self.orchestrator.bridges,
            router=self.orchestrator.router,
            memory=self.orchestrator.memory,
            messenger=self.orchestrator.debate.messenger,
        )
        self.orchestrator.router.set_quota_alert_callback(self._on_quota_alert)

    def _get_boss_private_chat_id(self) -> Optional[str]:
        """Return first positive user ID (1-1 private chat with Lan), falling back to group chat."""
        for uid in sorted(self.allowed_ids):
            if uid > 0:
                return str(uid)
        return self.orchestrator.debate.messenger.group_chat_id or None

    async def _on_quota_alert(self, event: dict) -> None:
        """Send anti-spam (30-min) quota alert directly to Boss's 1-1 private chat with Lan."""
        target_chat = self._get_boss_private_chat_id()
        if not target_chat:
            return
        code = event.get("error_code", "429")
        model = event.get("model", "unknown")
        fb = event.get("fallback_model", "Free Pool")
        reason_vi = (
            "đã hết hạn mức (429 Quota Exceeded)"
            if code == "429"
            else "không còn khả dụng trên API (404 Not Found)"
        )
        msg = (
            f"⚠️ CẢNH BÁO HẠN MỨC MODEL THÔNG MINH NHẤT:\n"
            f"• Model `{model}` vừa báo lỗi `{code}` ({reason_vi}).\n"
            f"• Em Lan đã tự động chuyển mượt sang `{fb}` để công việc của anh không bị gián đoạn.\n"
            f"• (Thông báo này tự giãn nhịp 30 phút/lần để tránh spam. Nếu muốn dùng bản Pro không giới hạn, anh có thể bật billing Google AI Studio hoặc điền `SUPERVISOR_API_KEY` trong `.env`)."
        )
        await self.orchestrator.debate.messenger.send_message("supervisor", msg, target_chat)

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
        await self._safe_reply(
            update,
            f"👋 Chào anh! Em là **MỘC** — Trợ lý AI Thiết kế Nội thất (AutoCAD + SketchUp + 3ds Max Chaos Corona) đang trực trên máy `{get_machine_name()}`.\n\n"
            f"{format_vietnamese_command_guide()}",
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
        skp_stats = self.orchestrator.memory.get_skp_catalog_stats()
        zalo_stats = self.orchestrator.memory.get_zalo_archive_stats()
        playbooks_count = len(self.orchestrator.memory.list_playbooks(active_only=True))
        debate_st = self.orchestrator.debate.get_active_status()
        debate_line = (
            f"🟢 Đang chạy #{debate_st['study_id']} (Vòng {debate_st['round']}): {debate_st['topic']}"
            if debate_st["running"]
            else "⚪ Đang nghỉ"
        )
        sup_slot = self.orchestrator.router.supervisor_slot
        sup_model = f"{sup_slot.name} (`{sup_slot.model_smart}`)" if sup_slot else "Free Pool Fallback"
        sup_bot_st = (
            f"🟢 Bot thứ 3 riêng (`{self.orchestrator.debate.messenger.supervisor_name}`)"
            if self.orchestrator.debate.messenger.has_dedicated_supervisor_bot()
            else f"🟡 Chế độ gộp `[{self.orchestrator.debate.messenger.supervisor_name}]` (thêm `TELEGRAM_SUPERVISOR_BOT_TOKEN` để bật avatar riêng)"
        )
        await update.message.reply_text(
            f"📊 TRẠNG THÁI HỆ THỐNG\n"
            f"• Máy đang trực: `{get_machine_name()}`\n"
            f"• Kho bộ nhớ: `{mem_root}`\n"
            f"• GPU: {gpu['name']} ({gpu['total_vram_gb']}GB VRAM, đang dùng {gpu['used_pct']}%)\n"
            f"• LLM Route: {route['provider'].upper()} — `{route['model']}`\n"
            f"  ({route['reason']})\n"
            f"• Supervisor Bot: {sup_bot_st}\n"
            f"• Supervisor Model: {sup_model}\n"
            f"• Execution Mode: `{self.orchestrator.execution_mode.upper()}` (Fast Ops / Heavy CNC)\n"
            f"• Maker–Critic: {debate_line}\n"
            f"• Playbooks 100/100: {playbooks_count} mẫu sẵn sàng tái sử dụng\n"
            f"• AutoCAD (COM): {acad_ok}\n"
            f"• SketchUp (:8081): {su_ok}\n"
            f"• 3ds Max (:8082): {mx_ok}\n"
            f"• Kho .skp đã lập chỉ mục: {skp_stats['total']} file (đã học sâu: {skp_stats['learned']})\n"
            f"• Kho file Zalo tự lưu: {zalo_stats['total']} file (canh `{self.zalo_folder_watcher.watch_dir}` -> `{self.zalo_folder_watcher.archive_dir}`)\n"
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
        group_chat = self.orchestrator.debate.messenger.group_chat_id or chat_id
        res = await self.orchestrator.resume_all_work(chat_id=group_chat)
        act = res.get("action")
        if act in ("started_study_queue", "seeded_core_cnc", "started_cad_max_deep"):
            await update.message.reply_text(
                "🚀 Em Lan đã **BẬT LẠI CHẾ ĐỘ TỰ ĐIỀU PHỐI** và cho MỘC–MAI chạy tiếp các đầu việc còn lại!\n"
                "💡 Anh chỉ cần nhắn khi muốn thay đổi/giao việc mới (em sẽ ưu tiên việc anh trước rồi tự quay lại làm tiếp), hoặc nhắn `tạm dừng` / `/stop_task` bất cứ lúc nào ạ."
            )
        elif act == "busy":
            st = self.orchestrator.debate.get_active_status()
            await update.message.reply_text(
                f"⏳ Chế độ tự điều phối đang bật — đội đang chạy ({st.get('topic') or 'Học sâu CAD/Max'}). "
                "Dùng `/steer` để bổ sung hoặc `/stop_task` để tạm dừng."
            )
        else:
            await update.message.reply_text("✅ Đã bật lại chế độ tự điều phối! Hiện toàn bộ đầu việc trong hàng đợi đều đã hoàn thành.")

    async def cmd_study_pause(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        self.orchestrator.pause_all_work(reason="Lệnh /study_pause từ Telegram")
        await update.message.reply_text("⏸ Em Lan đã tạm dừng tất cả việc đang chạy & tạm tắt chế độ tự điều phối (giữ nguyên checkpoint). Nhắn `bắt đầu lại` hoặc `/study_start` để chạy tiếp ạ.")

    async def cmd_stop_task(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        res = self.orchestrator.pause_all_work(reason="Lệnh /stop_task từ Telegram")
        d_info = res["debate_info"]
        parts = []
        if res["debate_was_running"]:
            parts.append(
                f"🛑 Đã ngắt ngay phiên Maker–Critic #{d_info['study_id']} ({d_info['topic']}) tại vòng {d_info['round']} và lưu checkpoint."
            )
        if res["cad_max_stopped"]:
            parts.append("🛑 Đã dừng gọn luồng Học sâu CAD & 3ds Max (lưu nguyên checkpoint).")
        parts.append("⏸ Đã tạm tắt chế độ tự điều phối của Lan — nhắn `bắt đầu lại` hoặc `/study_start` khi anh muốn cho 2 em chạy tiếp ạ.")
        await update.message.reply_text("\n".join(parts))

    async def cmd_learn_cad_max(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        arg = " ".join(context.args or []).strip().lower()
        max_proj = int(arg) if arg.isdigit() and int(arg) > 0 else None
        group_chat = self.orchestrator.debate.messenger.group_chat_id or (
            str(update.effective_chat.id) if update.effective_chat else None
        )
        started = self.orchestrator.start_deep_cad_max_background(chat_id=group_chat, max_projects=max_proj)
        if not started:
            await update.message.reply_text(
                "⏳ Luồng Học sâu CAD & 3ds Max đang chạy nền rồi ạ! Anh dùng `/stop_task` nếu muốn dừng."
            )
        elif update.effective_chat and update.effective_chat.type == "private":
            await update.message.reply_text(
                f"🚀 Em Lan đã kích hoạt MỘC chạy học sâu {'toàn bộ kho' if max_proj is None else f'{max_proj} dự án'} CAD & 3ds Max (báo cáo từng lô 3 dự án vào `/reports`)."
            )

    async def cmd_steer(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        instruction = " ".join(context.args or []).strip()
        if not instruction:
            await update.message.reply_text("Cách dùng: `/steer đổi sang ván 18mm và ray âm Hafele`")
            return
        res = self.orchestrator.debate.steer_active_debate(instruction)
        if not res.get("ok"):
            await update.message.reply_text(f"❌ {res.get('error')}")
            return
        if res["running"]:
            await update.message.reply_text(
                f"🧭 Đã ghi nhận chỉ đạo lái hướng cho phiên #{res['study_id']} (sẽ áp dụng ngay vòng tiếp theo): \"{instruction}\""
            )
        else:
            await update.message.reply_text(
                f"🧭 Đã xếp hàng chỉ đạo (sẽ áp dụng khi phiên tự học tiếp theo chạy): \"{instruction}\""
            )

    async def cmd_playbooks(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        pbs = self.orchestrator.memory.list_playbooks(active_only=False)
        if not pbs:
            await update.message.reply_text(
                "📘 Chưa có Procedural Playbook nào. Mỗi khi 2 Bot chốt xong 100/100 một chủ đề CNC, hệ thống sẽ tự đúc kết vào đây (0đ)."
            )
            return
        lines = [
            f"#{p['id']} [{'ON' if p['active'] else 'OFF'}][{p['category']}] {p['title']} — tái sử dụng: {p['usage_count']} lần"
            for p in pbs[:15]
        ]
        await self._safe_reply(update, "📘 MẪU QUY TRÌNH ĐÃ TỰ ĐÚC KẾT (PLAYBOOKS 100/100):\n" + "\n".join(lines))

    async def cmd_mode(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        args = context.args or []
        if not args:
            await update.message.reply_text(
                f"⚙️ Chế độ làn thực thi hiện tại: `{self.orchestrator.execution_mode.upper()}`\n"
                "• `/mode auto` — Tự phân luồng Fast Ops (tiết kiệm) vs Heavy CNC (mặc định)\n"
                "• `/mode fast` — Ép hội thoại thường sang làn Fast Ops 1-turn\n"
                "• `/mode cnc` — Ép nạp đầy đủ ngữ cảnh CNC + Playbooks"
            )
            return
        new_mode = self.orchestrator.set_execution_mode(args[0])
        await update.message.reply_text(f"✅ Đã chuyển Execution Mode sang `{new_mode.upper()}`.")

    async def _deliver_supervisor_response(self, update: Update, res: dict, chat_id: Optional[str]) -> None:
        unlearned = res.get("unlearned_skp") or []
        buttons = [
            [
                InlineKeyboardButton(
                    f"🧠 Học sâu .skp: {s['file_name'][:28]}",
                    callback_data=f"learn_skp_id:{s['id']}",
                )
            ]
            for s in unlearned[:2]
        ]
        messenger = self.orchestrator.debate.messenger
        if messenger.has_dedicated_supervisor_bot():
            markup_dict = (
                {"inline_keyboard": [[{"text": b.text, "callback_data": b.callback_data} for b in row] for row in buttons]}
                if buttons
                else None
            )
            await messenger.send_message("supervisor", res["reply"], chat_id, reply_markup=markup_dict)
        else:
            kb = InlineKeyboardMarkup(buttons) if buttons else None
            prefix = f"[{messenger.supervisor_name}] "
            await self._safe_reply(update, prefix + res["reply"], reply_markup=kb)

    async def cmd_boss(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        query = " ".join(context.args or []).strip()
        if not query:
            await update.message.reply_text(
                "Cách dùng: `/boss tập trung cho anh vào bếp` hoặc `/boss lọc các dự án mới nhất trong D:\\2026`"
            )
            return
        chat_id = str(update.effective_chat.id) if update.effective_chat else "default"
        async with self._typing_indicator(update, context):
            res = await self.orchestrator.handle_supervisor_query(query, chat_id=chat_id)
            await self._deliver_supervisor_response(update, res, chat_id)

    async def _send_reports_inbox(self, update: Update, chat_id: Optional[str], via_private: bool = False) -> None:
        """Show COMPLETE summary table of all reports (#1..#N) with 1-tap Approve ALL, Revise ALL & per-report buttons."""
        self.orchestrator.memory.sync_existing_pdf_reports(get_standards_docs_dir())
        reports = sorted(self.orchestrator.memory.list_reports(limit=20), key=lambda r: int(r["id"]))
        open_ods = self.orchestrator.memory.list_open_decisions("open")

        if not reports:
            msg = (
                "📑 Hiện chưa có Báo cáo 100/100 nào trong kho `standards_docs`.\n"
                "Anh nhắn `Lan đốc thúc 2 em học tiêu chuẩn kỹ thuật` để MỘC–MAI bắt đầu soạn báo cáo mới ạ."
            )
            if via_private:
                await self._safe_reply(update, msg)
            else:
                await self.orchestrator.debate.messenger.send_message("supervisor", msg, chat_id)
            return

        status_icon = {
            "pending_review": "⏳ Chờ duyệt",
            "approved": "✅ Đã duyệt",
            "revision_requested": "✏️ Đang sửa",
        }
        pending = [r for r in reports if r["status"] == "pending_review"]
        approved_cnt = sum(1 for r in reports if r["status"] == "approved")
        lines = [
            f"📑 BẢNG TỔNG HỢP BÁO CÁO ({len(reports)} báo cáo | {len(pending)} chờ duyệt | {approved_cnt} đã duyệt | {len(open_ods)} mục mở):",
            f"📂 Thư mục đồng bộ: `{get_standards_docs_dir()}`\n",
        ]
        for r in reports:
            st = status_icon.get(r["status"], r["status"])
            fname = Path(r["pdf_path"]).name if r.get("pdf_path") else ""
            lines.append(f"• **#{r['id']}** [{st}] {r['title']}\n  File: `{fname}`")

        lines.append("\n👉 Anh bấm nút bên dưới để **Duyệt / Sửa lại TẤT CẢ** 1 lần, hoặc bấm số **#1..#9** để xem & xử lý riêng từng báo cáo:")

        buttons: list[list[InlineKeyboardButton]] = []
        if pending:
            buttons.append(
                [
                    InlineKeyboardButton(f"✅ Duyệt TẤT CẢ ({len(pending)})", callback_data="rpt_approve_all:all"),
                    InlineKeyboardButton(f"✏️ Sửa lại TẤT CẢ ({len(pending)})", callback_data="rpt_revise_all:all"),
                ]
            )
        else:
            buttons.append(
                [
                    InlineKeyboardButton(f"✏️ Sửa lại TẤT CẢ ({len(reports)})", callback_data="rpt_revise_all:all"),
                ]
            )

        # Numbered grid (5 buttons per row) so Boss can open any report (#1..#20) in 1 tap
        row: list[InlineKeyboardButton] = []
        for r in reports:
            badge = "⏳" if r["status"] == "pending_review" else ("✅" if r["status"] == "approved" else "✏️")
            row.append(InlineKeyboardButton(f"{badge} #{r['id']}", callback_data=f"rpt_view:{r['id']}"))
            if len(row) == 5:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)

        if open_ods:
            buttons.append([InlineKeyboardButton(f"📌 Xem {len(open_ods)} Mục mở chờ chốt", callback_data="rpt_open:0")])

        text_out = "\n".join(lines)
        if via_private or not self.orchestrator.debate.messenger.has_dedicated_supervisor_bot():
            await self._safe_reply(update, text_out, reply_markup=InlineKeyboardMarkup(buttons))
        else:
            markup_dict = {
                "inline_keyboard": [[{"text": b.text, "callback_data": b.callback_data} for b in r_row] for r_row in buttons]
            }
            await self.orchestrator.debate.messenger.send_message("supervisor", text_out, chat_id, reply_markup=markup_dict)

    async def cmd_reports(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        chat_id = str(update.effective_chat.id) if update.effective_chat else None
        is_private = bool(update.effective_chat and update.effective_chat.type == "private")
        await self._send_reports_inbox(update, chat_id, via_private=is_private)

    async def cmd_study_queue(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update):
            return
        items = self.orchestrator.memory.list_study_queue()
        if not items:
            await update.message.reply_text("📭 Hàng đợi Tự học đang trống. Dùng `/study_add <chủ đề>` để thêm.")
            return
        lines = [f"#{i['id']} [{i['status']}] {i['topic']} (Vòng {i['current_round']}, Điểm {i['last_score']}/100)" for i in items[-15:]]
        await update.message.reply_text("📚 HÀNG ĐỢI TỰ HỌC 2 BOT:\n" + "\n".join(lines))

    async def cmd_learn_skp(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        chat_id = str(update.effective_chat.id) if update.effective_chat else None
        arg = " ".join(context.args or []).strip()

        # Refresh index quickly if empty and PORTFOLIO_ARCHIVE_DIR is configured
        stats = self.orchestrator.memory.get_skp_catalog_stats()
        portfolio_dir = os.getenv("PORTFOLIO_ARCHIVE_DIR", "").strip()
        if stats["total"] == 0 and portfolio_dir and Path(portfolio_dir).exists():
            await asyncio.to_thread(index_skp_directory, portfolio_dir, self.orchestrator.memory, "portfolio")
            stats = self.orchestrator.memory.get_skp_catalog_stats()

        if not arg:
            sample = self.orchestrator.memory.list_skp_catalog(only_unlearned=True, limit=10)
            lines = [
                f"• {s['project_name']} / `{s['file_name']}` ({round(s['size_bytes'] / (1024 * 1024), 1)}MB)"
                for s in sample
            ]
            msg = (
                f"📦 KHO FILE SKETCHUP (.SKP) THẬT: {stats['total']} file "
                f"(đã học sâu: {stats['learned']} | chưa học: {stats['unlearned']})\n"
                + ("\n".join(lines) if lines else "(Tất cả file đã được học sâu)")
                + "\n\nCách học sâu (mở SketchUp 2023 khi máy rảnh):\n"
                "• `/learn_skp Kiên` — học các file khớp tên công trình\n"
                "• `/learn_skp 3` — học lần lượt 3 file chưa học"
            )
            await self._safe_reply(update, msg)
            return

        if arg.isdigit():
            batch_n = max(1, min(int(arg), 10))
            targets = self.orchestrator.memory.list_skp_catalog(only_unlearned=True, limit=batch_n)
        else:
            targets = self.orchestrator.memory.search_skp_catalog(arg, only_unlearned=False, limit=5)

        if not targets:
            await update.message.reply_text(f"❌ Không tìm thấy file `.skp` nào khớp với `{arg}` trong kho.")
            return

        preview = "\n".join(f"• {t['project_name']} / `{t['file_name']}`" for t in targets)
        await update.message.reply_text(
            f"🚀 Bắt đầu mở SketchUp 2023 học sâu {len(targets)} file `.skp` (anh hạn chế thao tác SketchUp trong lúc chạy nhé):\n{preview}"
        )

        self._launch_skp_batch(targets, chat_id)

    def _launch_skp_batch(self, targets: list[dict], chat_id: Optional[str]) -> None:
        """Run deep-learning over a batch of .skp files in the background (shared by /learn_skp and 1-tap confirm)."""

        async def _run_batch() -> None:
            done_cnt = 0
            for t in targets:
                try:
                    res = await learn_from_skp(
                        t["file_path"],
                        bridges=self.orchestrator.bridges,
                        router=self.orchestrator.router,
                        memory=self.orchestrator.memory,
                        messenger=self.orchestrator.debate.messenger,
                        chat_id=chat_id,
                        source_label=f"Kho {t['source_group']} ({t['project_name']})",
                    )
                    if res.get("ok"):
                        done_cnt += 1
                except Exception as exc:
                    logger.warning("learn_from_skp failed for %s: %s", t["file_path"], exc)
            await self.orchestrator.debate.messenger.send_message(
                "maker", f"🏁 Đã hoàn tất lô học sâu {done_cnt}/{len(targets)} file `.skp`.", chat_id
            )

        asyncio.create_task(_run_batch())

    # ------------------------------------------------------------------
    # Smart Vietnamese intent routing (shared by MỘC main bot + LAN private chat)
    # ------------------------------------------------------------------
    _MAX_PENDING_VI_INTENTS = 50

    def _remember_pending_intent(self, decision, chat_id: Optional[str]) -> str:
        token = uuid.uuid4().hex[:8]
        self._pending_vi_intents[token] = {
            "intent": decision.intent,
            "text": decision.normalized_text,
            "summary_vi": decision.summary_vi,
            "chat_id": chat_id,
        }
        while len(self._pending_vi_intents) > self._MAX_PENDING_VI_INTENTS:
            self._pending_vi_intents.pop(next(iter(self._pending_vi_intents)))  # drop oldest
        return token

    async def _apply_smart_intent(
        self,
        update: Update,
        context: Optional[ContextTypes.DEFAULT_TYPE],
        txt: str,
        chat_id: Optional[str],
    ) -> bool:
        """2-tier Vietnamese intent routing. Returns True if the message was fully handled here."""
        decision = await self.orchestrator.classify_intent_smart(txt, chat_id=chat_id or "default")
        if decision.intent == "chat":
            return False

        if decision.needs_confirm:
            token = self._remember_pending_intent(decision, chat_id)
            kb = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("✅ Đúng, chạy luôn", callback_data=f"vi_confirm:{token}"),
                        InlineKeyboardButton("❌ Hủy / nói rõ hơn", callback_data=f"vi_cancel:{token}"),
                    ]
                ]
            )
            await self._safe_reply(update, f"🤔 Ý anh là: {decision.summary_vi} — đúng không ạ?", reply_markup=kb)
            return True

        # Safe read-only intents run immediately. Command handlers only need `.args`, so a shim is enough.
        ctx = context if context is not None else SimpleNamespace(args=[])
        if decision.intent == "help":
            await self._safe_reply(update, format_vietnamese_command_guide())
            return True
        handlers = {
            "status": self.cmd_status,
            "playbooks": self.cmd_playbooks,
            "study_queue": self.cmd_study_queue,
            "zalo_files": self.cmd_zalo_files,
            "view_reports": self.cmd_reports,
            "stop_task": self.cmd_stop_task,
            "resume_all": self.cmd_study_start,
        }
        handler = handlers.get(decision.intent)
        if handler is not None:
            await handler(update, ctx)  # type: ignore[arg-type]
            return True
        if decision.intent == "progress_report":
            res = await self.orchestrator.handle_supervisor_progress_report(txt, chat_id=chat_id or "default")
            await self._safe_reply(update, res["reply"])
            return True
        return False  # e.g. project_analysis / steer: let the normal pipeline handle it

    async def _execute_confirmed_intent(self, query, intent: str, text: str, chat_id: Optional[str]) -> None:
        """Actually perform a heavy intent after the user pressed '✅ Đúng, chạy luôn'."""
        group_chat = self.orchestrator.debate.messenger.group_chat_id or chat_id

        if intent == "stop_task":
            res = self.orchestrator.debate.interrupt_now(reason=text[:120])
            cad_stopped = self.orchestrator.stop_cad_max_learning()
            msg = "🛑 Không có tác vụ nền nào đang chạy để dừng ạ."
            if res.get("was_running"):
                msg = f"🛑 Đã dừng phiên #{res['study_id']} ({res['topic']}) tại vòng {res['round']} và lưu checkpoint."
            elif cad_stopped:
                msg = "🛑 Đã dừng luồng Học sâu CAD & 3ds Max (giữ nguyên checkpoint)."
            await query.edit_message_text(msg)

        elif intent == "learn_cad_max":
            started = self.orchestrator.start_deep_cad_max_background(chat_id=group_chat)
            await query.edit_message_text(
                "🚀 Đã kích hoạt Học sâu CAD & 3ds Max trong nền (báo cáo từng lô 3 dự án vào /reports)."
                if started
                else "⏳ Em MỘC đang chạy học sâu CAD & 3ds Max rồi ạ!"
            )

        elif intent == "learn_skp":
            memory = self.orchestrator.memory
            portfolio_dir = os.getenv("PORTFOLIO_ARCHIVE_DIR", "").strip()
            if memory.get_skp_catalog_stats()["total"] == 0 and portfolio_dir and Path(portfolio_dir).exists():
                await asyncio.to_thread(index_skp_directory, portfolio_dir, memory, "portfolio")
            targets = memory.list_skp_catalog(only_unlearned=True, limit=3)
            if not targets:
                await query.edit_message_text("✅ Không còn file .skp nào chưa học sâu trong kho ạ.")
                return
            preview = "\n".join(f"• {t['project_name']} / {t['file_name']}" for t in targets)
            await query.edit_message_text(
                f"🚀 Bắt đầu mở SketchUp 2023 học sâu {len(targets)} file .skp (anh hạn chế thao tác SketchUp trong lúc chạy nhé):\n{preview}"
            )
            self._launch_skp_batch(targets, group_chat)

        elif intent == "learn_portfolio":
            target_dir = self.orchestrator.extract_windows_path(text) or os.getenv("PORTFOLIO_ARCHIVE_DIR", "").strip()
            if not target_dir or not Path(target_dir).exists():
                await query.edit_message_text(
                    "❓ Em chưa biết quét thư mục nào. Anh gửi kèm đường dẫn, VD: D:\\2026 (hoặc cấu hình PORTFOLIO_ARCHIVE_DIR)."
                )
                return
            await query.edit_message_text(f"📂 Em bắt đầu quét kho công trình: {target_dir}")
            asyncio.create_task(
                self.orchestrator.portfolio.run_tier1_with_vision(
                    target_dir,
                    self.orchestrator.router,
                    self.orchestrator.debate.messenger,
                    group_chat,
                    debate_engine=self.orchestrator.debate,
                )
            )

        elif intent == "study_start":
            res = await self.orchestrator.handle_supervisor_dispatch_study(text, chat_id=group_chat)
            await query.edit_message_text(res["reply"][:3900])

        elif intent == "build_3d":
            await query.edit_message_text("📐 Em MỘC đang lập kế hoạch dựng 3D & kiểm định chuẩn VN...")
            res = await self.orchestrator.prepare_nl_3d_blueprint(text)
            aid = res["approval_id"]
            audit = res["audit"]
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Dựng vào SketchUp", callback_data=f"approve_bp:{aid}")]])
            caption = f"📐 Kế hoạch dựng 3D ({len(res['layout']['items'])} món)\n• Kiểm định chuẩn VN: {audit['summary']}"
            with open(res["blueprint_image_path"], "rb") as img:
                await query.message.reply_photo(photo=img, caption=caption[:1000], reply_markup=kb)
            await self._mai_audit_3d_stage(
                stage_name=f"Ý tưởng dựng 3D: {text[:80]}",
                layout_data=res["layout"],
                audit_data=audit,
                chat_id=chat_id,
            )

        else:
            # Never claim to run something we don't actually execute.
            await query.edit_message_text(
                f"⚠️ Em hiểu ý anh là: {intent}, nhưng chưa có thao tác tự động cho việc này. Anh dùng lệnh / tương ứng giúp em nhé."
            )

    async def cmd_zalo_files(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        cat_arg = (context.args[0].strip().lower() if context.args else "") or None
        # Trigger an immediate lightweight archive sweep first so the list is up to date
        newly = await asyncio.to_thread(self.zalo_folder_watcher.archive_new_files)
        stats = self.orchestrator.memory.get_zalo_archive_stats()
        files = self.orchestrator.memory.list_zalo_archived_files(category=cat_arg, limit=15)
        cats = ", ".join(f"{k}: {v}" for k, v in sorted(stats["by_category"].items())) or "chưa có"
        lines = [
            f"• [{f['category']}] `{f['file_name']}` ({round(f['size_bytes'] / (1024 * 1024), 2)}MB) — {f['received_at'][:16]}"
            for f in files
        ]
        header = (
            f"🗂️ KHO FILE ZALO TỰ ĐỘNG LƯU: {stats['total']} file ({cats})\n"
            f"• Canh thư mục: `{self.zalo_folder_watcher.watch_dir}`\n"
            f"• Lưu vĩnh viễn tại: `{self.zalo_folder_watcher.archive_dir}`"
            + (f"\n• Vừa gom thêm: {len(newly)} file mới" if newly else "")
        )
        body = "\n".join(lines) if lines else "(Chưa có file nào được tải vào thư mục canh Zalo)"
        await self._safe_reply(update, f"{header}\n\n{body}")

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
            async with self._typing_indicator(update, context):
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
            async with self._typing_indicator(update, context):
                analysis = await self.orchestrator.router.chat_text(
                    agent_name="vision_qa",
                    system_prompt=(
                        "Bạn là MỘC — Chuyên gia phân tích ảnh mẫu thiết kế nội thất (SketchUp + 3ds Max Chaos Corona). "
                        "Trích xuất ngắn gọn (<1200 ký tự) bằng tiếng Việt: (1) Phong cách & bảng màu, (2) Mã/nhóm vật liệu gợi ý (An Cường, đá, nan gỗ...), "
                        "(3) Tỷ lệ chia khoang/cánh/vách ốp để dựng SketchUp, (4) Đồ rời cần tìm từ thư viện .max."
                    ),
                    user_prompt=caption,
                    image_paths=[str(local_img)],
                )
                self.orchestrator.memory.add_note(
                    content=f"[Ảnh mẫu {local_img.name}] {analysis[:400]}",
                    source="telegram",
                )
                await self._safe_reply(update, f"🖼️ Phân tích ảnh mẫu:\n\n{analysis}")
        except Exception as exc:
            await update.message.reply_text(f"❌ Lỗi phân tích ảnh mẫu: {exc}")

    async def _process_natural_text(
        self,
        update: Update,
        txt: str,
        source: str = "telegram",
        context: Optional[ContextTypes.DEFAULT_TYPE] = None,
    ) -> None:
        if not update.message:
            return
        intent = self.orchestrator.detect_autonomous_intent(txt)
        chat_id = str(update.effective_chat.id) if update.effective_chat else None

        if intent == "interrupt_debate":
            res = self.orchestrator.debate.interrupt_now(reason=txt[:120])
            cad_stopped = self.orchestrator.stop_cad_max_learning()
            msg_parts = []
            if res["was_running"]:
                msg_parts.append(
                    f"🛑 Đã dừng ngay phiên Maker–Critic #{res['study_id']} ({res['topic']}) tại vòng {res['round']} và lưu tiến độ."
                )
            if cad_stopped:
                msg_parts.append("🛑 Đã dừng gọn luồng Học sâu CAD & 3ds Max (giữ nguyên checkpoint).")
            await update.message.reply_text("\n".join(msg_parts) or "🛑 Đã dừng tác vụ nền.")
            return

        if intent == "steer_debate":
            clean_inst = self.orchestrator.extract_steer_instruction(txt)
            res = self.orchestrator.debate.steer_active_debate(clean_inst)
            await update.message.reply_text(
                f"🧭 Đã tiêm chỉ đạo lái hướng vào vòng kế tiếp của phiên #{res['study_id']}: \"{clean_inst}\""
            )
            return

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

        if intent == "view_reports":
            await self._send_reports_inbox(update, chat_id, via_private=False)
            return

        if intent == "progress_report":
            res = await self.orchestrator.handle_supervisor_progress_report(txt, chat_id=chat_id or "default")
            await self._deliver_supervisor_response(update, res, chat_id)
            return

        if intent == "deep_learn_cad_max":
            started = self.orchestrator.start_deep_cad_max_background(chat_id=chat_id)
            if not started:
                await self.orchestrator.debate.messenger.send_message(
                    "supervisor",
                    "⏳ Em MỘC đang chạy học sâu CAD & 3ds Max rồi ạ. Anh dùng `/reports` để xem các lô đã xong hoặc `/stop_task` để dừng.",
                    chat_id,
                )
            return

        if intent == "supervisor_dispatch":
            res = await self.orchestrator.handle_supervisor_dispatch_study(txt, chat_id=chat_id)
            await self._deliver_supervisor_response(update, res, chat_id)
            return

        if intent == "study_debate":
            urls = re.findall(r"https?://\S+", txt)
            topic = re.sub(r"https?://\S+", "", txt).strip()
            low_topic = topic.lower()
            is_generic_continue = (
                not urls
                and any(k in low_topic for k in ("tiếp tục", "học tiếp", "đúc kết", "học và tổng hợp"))
                and not any(k in low_topic for k in ("bếp", "tủ áo", "kệ", "vách", "bàn", "lavabo", "sofa", "giường"))
            )
            if is_generic_continue:
                res = await self.orchestrator.handle_supervisor_dispatch_study(txt, chat_id=chat_id)
                await self._deliver_supervisor_response(update, res, chat_id)
                return
            pre = self.orchestrator.preempt_with_boss_study(topic, urls, chat_id=chat_id)
            sid = pre["study_id"]
            pre_note = " (đã tạm gác việc nền cũ lưu checkpoint để làm việc anh trước, xong sẽ tự quay lại tiếp tục)" if pre["preempted_background"] else ""
            await update.message.reply_text(
                f"🚀 Nhận lệnh ưu tiên #{sid}: \"{topic}\"{pre_note}.\n"
                "Em MỘC và MAI bắt đầu thực hiện & chấm chéo đến 100/100 ngay! (Nhắn `tạm dừng` hoặc `đổi sang: ...` bất cứ lúc nào)"
            )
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

        if intent == "project_analysis":
            res = await self.orchestrator.handle_supervisor_query(txt, chat_id=chat_id or "default")
            await self._deliver_supervisor_response(update, res, chat_id)
            return

        # Try accent-free / slang / action-first intent understanding BEFORE persona chat
        # so "Lan ơi xem bảng tổng hợp báo cáo" or "Lan duyệt hết báo cáo" executes immediately!
        if await self._apply_smart_intent(update, context, txt, chat_id):
            return

        persona = self.orchestrator.detect_addressed_persona(txt)
        if persona == "supervisor":
            res = await self.orchestrator.handle_supervisor_query(txt, chat_id=chat_id or "default")
            await self._deliver_supervisor_response(update, res, chat_id)
            return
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

    @asynccontextmanager
    async def _typing_indicator(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> AsyncIterator[None]:
        """Keep Telegram's 'typing...' indicator alive while the bot is thinking."""
        chat_id = update.effective_chat.id if update.effective_chat else None
        stop_evt = asyncio.Event()

        async def _pulse() -> None:
            while not stop_evt.is_set() and chat_id is not None:
                try:
                    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(stop_evt.wait(), timeout=4.0)
                except asyncio.TimeoutError:
                    continue

        task = asyncio.create_task(_pulse()) if chat_id is not None else None
        try:
            yield
        finally:
            stop_evt.set()
            if task:
                task.cancel()
                try:
                    await task
                except BaseException:
                    pass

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
        async with self._typing_indicator(update, context):
            try:
                await self._process_natural_text(update, update.message.text.strip(), source="telegram", context=context)
            except Exception as exc:
                logger.exception("Error in on_text: %s", exc)
                try:
                    await self._safe_reply(
                        update,
                        f"❌ Em gặp lỗi khi xử lý tin nhắn ({type(exc).__name__}): {str(exc)[:300]}",
                    )
                except Exception:
                    pass

    async def on_error(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Global error handler so Telegram failures are never completely silent."""
        logger.exception("Unhandled Telegram error: %s", context.error)
        if isinstance(update, Update) and update.effective_message:
            try:
                await update.effective_message.reply_text(
                    f"⚠️ Lỗi hệ thống tạm thời ({type(context.error).__name__}): {str(context.error)[:280]}"
                )
            except Exception:
                pass

    async def on_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query or not self._is_authorized(update):
            return
        await query.answer()
        action, _, aid = (query.data or "").partition(":")

        if action == "vi_cancel":
            self._pending_vi_intents.pop(aid, None)
            await query.edit_message_text("👌 Dạ vâng ạ, em đã hủy. Anh nhắn lại ý cụ thể hơn để em làm đúng 100% nhé!")
            return
        if action == "vi_confirm":
            pending = self._pending_vi_intents.pop(aid, None)
            if not pending:
                await query.edit_message_text("⚠️ Yêu cầu xác nhận đã hết hạn, anh nhắn lại giúp em nhé!")
                return
            try:
                await self._execute_confirmed_intent(query, pending["intent"], pending["text"], pending["chat_id"])
            except Exception as exc:
                logger.exception("vi_confirm failed: %s", exc)
                await query.message.reply_text(f"❌ Em chạy chưa được ({type(exc).__name__}): {str(exc)[:250]}")
            return

        if action == "approve_rule":
            rec = self.orchestrator.memory.get_approval(aid)
            if rec:
                p = rec["payload"]
                rid = self.orchestrator.memory.add_user_rule(p["title"], p["content"], scope=p["scope"])
                self.orchestrator.core_md.approve_cnc_rule(p["content"])
                self.orchestrator.memory.update_approval_status(aid, "approved")
                await query.edit_message_text(
                    f"✅ Đã lưu quy tắc #{rid} vào Bộ nhớ dài hạn (`/memory`) và chốt vào `USER.md` trên Google Drive."
                )
        elif action == "reject_rule":
            self.orchestrator.memory.update_approval_status(aid, "rejected")
            await query.edit_message_text("👌 Đã bỏ qua, không lưu quy tắc.")
        elif action in ("approve_bp", "approve_shop"):
            chat_id = str(update.effective_chat.id) if update.effective_chat else None
            is_shop = action == "approve_shop"
            label = "Bản vẽ Bổ Kỹ thuật" if is_shop else "Kế hoạch dựng 3D"
            await query.message.reply_text(
                f"🚀 Em MỘC đang dựng {label} vào SketchUp 2023 và chạy vòng lặp tự soi 2 góc nhìn (Phối cảnh + Mặt đứng, tối đa 5 vòng) cùng em MAI..."
            )
            res = (
                await self.orchestrator.execute_approved_shop_drawing(aid, use_visual_qa=True, max_iterations=5)
                if is_shop
                else await self.orchestrator.execute_approved_blueprint(aid, use_visual_qa=True, max_iterations=5)
            )
            await self._deliver_visual_qa_result(query, res, label, chat_id)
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
        elif action == "learn_skp_id":
            chat_id = str(update.effective_chat.id) if update.effective_chat else None
            target = next((s for s in self.orchestrator.memory.list_skp_catalog(limit=500) if str(s["id"]) == str(aid)), None)
            if not target:
                await query.message.reply_text(f"❌ Không tìm thấy file `.skp` #{aid} trong danh mục.")
            else:
                await query.message.reply_text(
                    f"🧠 Bot Quản lý đã giao em MỘC mở học sâu file `{target['file_name']}` ({target['project_name']})..."
                )
                asyncio.create_task(
                    learn_from_skp(
                        target["file_path"],
                        self.orchestrator.bridges,
                        self.orchestrator.router,
                        self.orchestrator.memory,
                        self.orchestrator.debate.messenger,
                        chat_id,
                    )
                )
        elif action == "rpt_approve_all":
            reports = self.orchestrator.memory.list_reports(limit=50)
            targets = [r for r in reports if r["status"] == "pending_review"]
            if not targets:
                await query.message.reply_text("✅ Tất cả báo cáo đã được duyệt trước đó rồi ạ!")
            else:
                approved_ids = []
                for r in targets:
                    rid = int(r["id"])
                    self.orchestrator.memory.update_report_status(rid, "approved", "Sếp duyệt hàng loạt 1-chạm trên Telegram")
                    if r.get("playbook_id"):
                        self.orchestrator.memory.set_playbook_active(int(r["playbook_id"]), True)
                    approved_ids.append(f"#{rid}")
                await query.message.reply_text(
                    f"✅ Đã **DUYỆT & CHỐT CHUẨN TẤT CẢ {len(approved_ids)} BÁO CÁO** ({', '.join(approved_ids)})!\n"
                    "Toàn bộ quy chuẩn đã được kích hoạt trong kho Playbooks để MỘC–MAI áp dụng cho các dự án tới."
                )
        elif action == "rpt_revise_all":
            reports = self.orchestrator.memory.list_reports(limit=50)
            targets = [r for r in reports if r["status"] == "pending_review"] or reports
            if not targets:
                await query.message.reply_text("📭 Không có báo cáo nào để yêu cầu sửa lại.")
            else:
                rev_ids = []
                for r in targets:
                    rid = int(r["id"])
                    self.orchestrator.memory.update_report_status(rid, "revision_requested", "Sếp yêu cầu sửa lại toàn bộ báo cáo")
                    self.orchestrator.memory.enqueue_study_topic(f"Sửa & hoàn thiện lại: {r['title']}", [])
                    rev_ids.append(f"#{rid}")
                group_chat = self.orchestrator.debate.messenger.group_chat_id or (
                    str(update.effective_chat.id) if update.effective_chat else None
                )
                self.orchestrator.debate.start_queue_background(chat_id=group_chat)
                await query.message.reply_text(
                    f"✏️ Em Lan đã đánh dấu **SỬA LẠI TẤT CẢ {len(rev_ids)} BÁO CÁO** ({', '.join(rev_ids)}) và đưa vào hàng đợi cho MỘC–MAI chấm chéo lại.\n"
                    "💡 Anh có thể nhắn `/steer <yêu cầu sửa cụ thể>` để lái hướng hoặc `/stop_task` để dừng bất cứ lúc nào!"
                )
        elif action == "rpt_view":
            rpt = self.orchestrator.memory.get_report(int(aid)) if aid.isdigit() else None
            if not rpt:
                await query.message.reply_text(f"❌ Không tìm thấy Báo cáo #{aid}.")
            else:
                fname = Path(rpt["pdf_path"]).name if rpt.get("pdf_path") else "(không có file)"
                detail = (
                    f"📄 **BÁO CÁO #{rpt['id']}** [{rpt['status']}]\n"
                    f"• Tiêu đề: {rpt['title']}\n"
                    f"• Tóm tắt: {rpt.get('summary') or '(chuẩn sản xuất 100/100)'}\n"
                    f"• File: `{fname}`"
                )
                kb = InlineKeyboardMarkup(
                    [
                        [
                            InlineKeyboardButton(f"✅ Duyệt #{rpt['id']}", callback_data=f"rpt_approve:{rpt['id']}"),
                            InlineKeyboardButton(f"📄 Tải PDF #{rpt['id']}", callback_data=f"rpt_pdf:{rpt['id']}"),
                        ],
                        [
                            InlineKeyboardButton(f"✏️ Sửa lại #{rpt['id']}", callback_data=f"rpt_revise:{rpt['id']}"),
                            InlineKeyboardButton("⬅️ Về bảng tổng hợp", callback_data="rpt_back:0"),
                        ],
                    ]
                )
                await query.message.reply_text(detail, reply_markup=kb)
        elif action == "rpt_back":
            chat_id = str(update.effective_chat.id) if update.effective_chat else None
            is_private = bool(update.effective_chat and update.effective_chat.type == "private")
            await self._send_reports_inbox(update, chat_id, via_private=is_private)
        elif action == "rpt_pdf":
            rpt = self.orchestrator.memory.get_report(int(aid)) if aid.isdigit() else None
            if not rpt or not rpt.get("pdf_path") or not Path(rpt["pdf_path"]).exists():
                await query.message.reply_text(f"❌ Không tìm thấy file PDF của Báo cáo #{aid}.")
            else:
                pdf_p = Path(rpt["pdf_path"])
                with open(pdf_p, "rb") as doc:
                    await query.message.reply_document(
                        document=doc,
                        filename=pdf_p.name,
                        caption=f"📄 Báo cáo #{rpt['id']}: {rpt['title']} ({rpt['status']})",
                    )
        elif action == "rpt_approve":
            rpt = self.orchestrator.memory.get_report(int(aid)) if aid.isdigit() else None
            if not rpt:
                await query.message.reply_text(f"❌ Không tìm thấy Báo cáo #{aid}.")
            else:
                self.orchestrator.memory.update_report_status(int(aid), "approved", "Sếp duyệt 1-chạm trên Telegram")
                if rpt.get("playbook_id"):
                    self.orchestrator.memory.set_playbook_active(int(rpt["playbook_id"]), True)
                await query.message.reply_text(
                    f"✅ Đã **DUYỆT & CHỐT CHUẨN** Báo cáo #{aid} ({rpt['title']})!\n"
                    "Tiêu chuẩn này đã được đánh dấu chính thức trong kho Playbooks để MỘC–MAI áp dụng cho các dự án tới."
                )
        elif action == "rpt_open":
            ods = self.orchestrator.memory.list_open_decisions("open")
            if not ods:
                await query.message.reply_text("🎉 Hiện không còn Mục mở nào chờ chốt!")
            else:
                od_lines = [f"• #{o['id']}: {o['description']}" for o in ods[:12]]
                await query.message.reply_text(
                    "📌 CÁC MỤC MỞ ĐANG CHỜ ANH CHỐT:\n"
                    + "\n".join(od_lines)
                    + "\n\n💡 Anh chỉ cần nhắn: `Chốt ván 17, hở cánh 3mm, chỉ dán cạnh 1mm` để khóa ngay vào chuẩn xưởng!"
                )
        elif action == "rpt_revise":
            rpt = self.orchestrator.memory.get_report(int(aid)) if aid.isdigit() else None
            if not rpt:
                await query.message.reply_text(f"❌ Không tìm thấy Báo cáo #{aid}.")
            else:
                self.orchestrator.memory.update_report_status(int(aid), "revision_requested", "Sếp yêu cầu MỘC-MAI sửa lại")
                sid = self.orchestrator.memory.enqueue_study_topic(f"Sửa & hoàn thiện lại: {rpt['title']}", [])
                group_chat = self.orchestrator.debate.messenger.group_chat_id or (
                    str(update.effective_chat.id) if update.effective_chat else None
                )
                self.orchestrator.debate.start_queue_background(chat_id=group_chat)
                await query.message.reply_text(
                    f"✏️ Em Lan đã đánh dấu Báo cáo #{aid} cần sửa và giao lại chủ đề #{sid} cho MỘC–MAI chấm chéo lại.\n"
                    "💡 Anh có thể nhắn thêm `/steer <yêu cầu sửa cụ thể>` để 2 em sửa đúng điểm anh muốn!"
                )

    async def _deliver_visual_qa_result(
        self,
        query,
        res: dict,
        label: str,
        chat_id: Optional[str],
    ) -> None:
        """Deliver 2-view (Perspective + Front Elevation) verified screenshots & 5-loop QA report to Telegram."""
        if not res.get("ok"):
            await query.message.reply_text(
                f"❌ Không dựng được {label} vào SketchUp 2023: {res.get('error')}\n"
                "💡 Anh kiểm tra xem SketchUp 2023 đã mở và plugin `ai_bridge.rb` đang chạy trên cổng 8081 chưa nhé."
            )
            return

        iters = res.get("iterations_used", 1)
        passed = bool(res.get("passed", True))
        report = res.get("report") or {}
        verdict = "✅ ĐẠT CHUẨN 2 GÓC NHÌN" if passed else "⚠️ CÒN ĐIỂM CẦN ANH QUYẾT SAU 5 VÒNG"
        extra_note = ""
        if not passed:
            issues = (report.get("collisions") or []) + (report.get("floating_items") or [])
            if report.get("fix_instructions"):
                issues.append(report["fix_instructions"])
            if issues:
                extra_note = "\n• Lỗi còn lại: " + "; ".join(str(x) for x in issues[:4])

        await query.message.reply_text(
            f"{verdict} — {label} ({iters}/5 vòng tự soi & tự sửa)\n"
            f"• {res.get('message', 'Đã dựng xong vào SketchUp 2023')}{extra_note}\n"
            "• Anh bấm Ctrl+Z 1 lần trong SketchUp nếu muốn hoàn tác."
        )

        persp = res.get("perspective_image")
        elev = res.get("elevation_image")
        if persp and Path(persp).exists():
            await self.orchestrator.debate.messenger.send_photo(
                Path(persp),
                f"🧐 [Góc 1/2 — Phối cảnh 3D] Em MAI nghiệm thu sau vòng {iters}/5 ({label}).",
                chat_id,
            )
        if elev and Path(elev).exists():
            await self.orchestrator.debate.messenger.send_photo(
                Path(elev),
                f"📐 [Góc 2/2 — Mặt đứng chính diện] Em MAI nghiệm thu chia cánh/tỷ lệ sau vòng {iters}/5 ({label}).",
                chat_id,
            )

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

    async def _lan_autonomous_watchdog_loop(self) -> None:
        """LAN Autonomous Supervisor loop: checks every 60s, recovers stuck jobs, and dispatches remaining work."""
        await asyncio.sleep(10)
        while True:
            try:
                res = await self.orchestrator.run_lan_autopilot_tick()
                act = res.get("action")
                if act in ("started_study_queue", "seeded_core_cnc", "started_cad_max_deep"):
                    logger.info("LAN Autopilot dispatched next work: %s", res)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("LAN Autopilot tick error: %s", exc)
            await asyncio.sleep(60)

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

    async def _cmd_supervisor_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        await self._safe_reply(
            update,
            f"👋 Chào anh! Em là **{self.orchestrator.debate.messenger.supervisor_name}** (Bot Quản lý điều phối MỘC & MAI).\n"
            "Anh có thể nhắn tiếng Việt tự nhiên (kể cả không dấu/viết tắt) hoặc bấm dấu `/` để chọn nhanh:\n\n"
            f"{format_vietnamese_command_guide()}",
        )

    async def _on_supervisor_private_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle 1-1 private messages sent directly to @QUAN_LY_AI_NOI_THAT_BOT (never duplicates group msgs)."""
        if not self._is_authorized(update) or not update.message or not update.message.text:
            return
        txt = update.message.text.strip()
        chat_id = str(update.effective_chat.id) if update.effective_chat else "default"
        group_chat = self.orchestrator.debate.messenger.group_chat_id or chat_id
        intent = self.orchestrator.detect_autonomous_intent(txt)

        async with self._typing_indicator(update, context):
            if intent == "interrupt_debate":
                res = self.orchestrator.debate.interrupt_now(reason=txt[:120])
                cad_stopped = self.orchestrator.stop_cad_max_learning()
                msg_parts = []
                if res["was_running"]:
                    msg_parts.append(
                        f"🛑 Em Lan đã dừng ngay phiên Maker–Critic #{res['study_id']} ({res['topic']}) tại vòng {res['round']} và lưu tiến độ."
                    )
                if cad_stopped:
                    msg_parts.append("🛑 Em Lan đã dừng gọn luồng Học sâu CAD & 3ds Max (giữ nguyên checkpoint).")
                await self._safe_reply(update, "\n".join(msg_parts) or "🛑 Đã dừng tác vụ nền.")
                return
            if intent == "steer_debate":
                clean_inst = self.orchestrator.extract_steer_instruction(txt)
                res = self.orchestrator.debate.steer_active_debate(clean_inst)
                await self._safe_reply(
                    update,
                    f"🧭 Em Lan đã tiêm chỉ đạo lái hướng vào vòng kế tiếp của phiên #{res['study_id']}: \"{clean_inst}\"",
                )
                return
            if intent == "view_reports":
                await self._send_reports_inbox(update, chat_id, via_private=True)
                return
            if intent == "progress_report":
                res = await self.orchestrator.handle_supervisor_progress_report(txt, chat_id=chat_id)
                await self._safe_reply(update, res["reply"])
                return
            if intent == "deep_learn_cad_max":
                started = self.orchestrator.start_deep_cad_max_background(chat_id=group_chat)
                if started:
                    await self._safe_reply(
                        update,
                        "🚀 Em Lan đã giao MỘC chạy **Học sâu FULL** toàn bộ file CAD & 3ds Max trong kho (chia nhịp xuất báo cáo vào `/reports` sau mỗi 3 dự án). Anh nhắn `dừng lại` bất cứ lúc nào ạ.",
                    )
                else:
                    await self._safe_reply(update, "⏳ Em MỘC đang chạy học sâu CAD & 3ds Max rồi ạ!")
                return
            if intent in ("supervisor_dispatch", "study_debate"):
                res = await self.orchestrator.handle_supervisor_dispatch_study(txt, chat_id=group_chat)
                await self._safe_reply(update, res["reply"])
                return

            # 2-Tier Smart Vietnamese Intent Router for natural/follow-up/slang messages
            if await self._apply_smart_intent(update, context, txt, chat_id):
                return

            res = await self.orchestrator.handle_supervisor_query(txt, chat_id=chat_id)
            unlearned = res.get("unlearned_skp") or []
            buttons = [
                [
                    InlineKeyboardButton(
                        f"🧠 Học sâu .skp: {s['file_name'][:28]}",
                        callback_data=f"learn_skp_id:{s['id']}",
                    )
                ]
                for s in unlearned[:2]
            ]
            extra = ""
            if res.get("rule_proposal"):
                rp = res["rule_proposal"]
                extra = f"\n\n💡 Phát hiện quy chuẩn CNC mới ([{rp['scope']}]) — anh có muốn chốt vào `USER.md` & `/memory` không?"
                buttons.append(
                    [
                        InlineKeyboardButton("✅ Lưu quy tắc", callback_data=f"approve_rule:{rp['approval_id']}"),
                        InlineKeyboardButton("❌ Bỏ qua", callback_data=f"reject_rule:{rp['approval_id']}"),
                    ]
                )
            kb = InlineKeyboardMarkup(buttons) if buttons else None
            await self._safe_reply(update, res["reply"] + extra, reply_markup=kb)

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
        self.app.add_handler(CommandHandler("learn_skp", self.cmd_learn_skp))
        self.app.add_handler(CommandHandler("learn_cad_max", self.cmd_learn_cad_max))
        self.app.add_handler(CommandHandler("zalo_files", self.cmd_zalo_files))
        self.app.add_handler(CommandHandler("study_add", self.cmd_study_add))
        self.app.add_handler(CommandHandler("study_start", self.cmd_study_start))
        self.app.add_handler(CommandHandler("study_pause", self.cmd_study_pause))
        self.app.add_handler(CommandHandler("study_queue", self.cmd_study_queue))
        self.app.add_handler(CommandHandler("stop_task", self.cmd_stop_task))
        self.app.add_handler(CommandHandler("steer", self.cmd_steer))
        self.app.add_handler(CommandHandler("playbooks", self.cmd_playbooks))
        self.app.add_handler(CommandHandler("reports", self.cmd_reports))
        self.app.add_handler(CommandHandler("mode", self.cmd_mode))
        self.app.add_handler(CommandHandler(["boss", "supervisor"], self.cmd_boss))
        self.app.add_handler(MessageHandler(filters.Document.ALL, self.on_document))
        self.app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, self.on_voice))
        self.app.add_handler(MessageHandler(filters.PHOTO, self.on_photo))
        self.app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.on_text))
        self.app.add_handler(CallbackQueryHandler(self.on_callback))
        self.app.add_error_handler(self.on_error)

        portfolio_dir = os.getenv("PORTFOLIO_ARCHIVE_DIR", "").strip()
        if portfolio_dir and Path(portfolio_dir).exists():
            asyncio.create_task(
                asyncio.to_thread(index_skp_directory, portfolio_dir, self.orchestrator.memory, "portfolio")
            )

        # Import any existing PDFs in standards_docs/ so /reports shows them immediately
        self.orchestrator.memory.sync_existing_pdf_reports(get_standards_docs_dir())

        await self.app.initialize()
        try:
            bot_cmds = [BotCommand(cmd, desc) for cmd, desc, _ in VI_COMMAND_CATALOG]
            await self.app.bot.set_my_commands(bot_cmds, scope=BotCommandScopeAllGroupChats())
            await self.app.bot.set_my_commands(bot_cmds, scope=BotCommandScopeAllPrivateChats())
            await self.app.bot.set_my_commands(bot_cmds)
            logger.info("Registered %d Vietnamese commands on main Telegram bot (MỘC: groups + private).", len(bot_cmds))
        except Exception as exc:
            logger.warning("Could not register set_my_commands on main bot: %s", exc)
        await self.app.start()
        await self.app.updater.start_polling(drop_pending_updates=True)

        # Optional 3rd Bot (Supervisor LAN) poller: handles 1-1 private DMs + button callbacks + @LAN commands in groups
        if self.orchestrator.debate.messenger.has_dedicated_supervisor_bot():
            try:
                sup_token = self.orchestrator.debate.messenger.supervisor_token
                self.supervisor_app = Application.builder().token(sup_token).build()
                priv = filters.ChatType.PRIVATE
                # Allow LAN commands both in private DM AND when explicitly invoked as /cmd@LAN_bot in groups
                self.supervisor_app.add_handler(CommandHandler(["start", "help"], self._cmd_supervisor_start))
                self.supervisor_app.add_handler(CommandHandler("status", self.cmd_status))
                self.supervisor_app.add_handler(CommandHandler("reports", self.cmd_reports))
                self.supervisor_app.add_handler(CommandHandler("playbooks", self.cmd_playbooks))
                self.supervisor_app.add_handler(CommandHandler("study_start", self.cmd_study_start))
                self.supervisor_app.add_handler(CommandHandler("study_add", self.cmd_study_add))
                self.supervisor_app.add_handler(CommandHandler("study_queue", self.cmd_study_queue))
                self.supervisor_app.add_handler(CommandHandler("learn_cad_max", self.cmd_learn_cad_max))
                self.supervisor_app.add_handler(CommandHandler("learn_skp", self.cmd_learn_skp))
                self.supervisor_app.add_handler(CommandHandler("zalo_files", self.cmd_zalo_files))
                self.supervisor_app.add_handler(CommandHandler("steer", self.cmd_steer))
                self.supervisor_app.add_handler(CommandHandler("stop_task", self.cmd_stop_task))
                self.supervisor_app.add_handler(CommandHandler("mode", self.cmd_mode))
                self.supervisor_app.add_handler(CommandHandler("ping3d", self.cmd_ping3d))
                self.supervisor_app.add_handler(CommandHandler("massing", self.cmd_massing))
                self.supervisor_app.add_handler(
                    MessageHandler(
                        priv & filters.TEXT & ~filters.COMMAND,
                        self._on_supervisor_private_text,
                    )
                )
                self.supervisor_app.add_handler(CallbackQueryHandler(self.on_callback))
                self.supervisor_app.add_error_handler(self.on_error)
                await self.supervisor_app.initialize()
                try:
                    sup_cmds = [BotCommand(cmd, desc) for cmd, desc, _ in VI_COMMAND_CATALOG]
                    # Only show LAN's menu in Private Chats so Group `/` picker stays clean (MỘC only)
                    await self.supervisor_app.bot.delete_my_commands(scope=BotCommandScopeAllGroupChats())
                    await self.supervisor_app.bot.set_my_commands(sup_cmds, scope=BotCommandScopeAllPrivateChats())
                    logger.info("Registered %d Vietnamese commands on Supervisor bot (LAN: private scope).", len(sup_cmds))
                except Exception as exc:
                    logger.warning("Could not register set_my_commands on Supervisor bot: %s", exc)
                await self.supervisor_app.start()
                await self.supervisor_app.updater.start_polling(drop_pending_updates=True)
                logger.info("Supervisor Bot (LAN) started private-DM & callback polling.")
            except Exception as exc:
                logger.warning("Could not start Supervisor Bot private poller: %s", exc)
                self.supervisor_app = None

        self._reminder_task = asyncio.create_task(self._task_reminder_loop())
        self._zalo_watcher_task = asyncio.create_task(self.zalo_folder_watcher.run_forever())
        self._autopilot_task = asyncio.create_task(self._lan_autonomous_watchdog_loop())
        logger.info("Telegram Bot started polling + LAN Autonomous Watchdog (60s) + Zalo watcher.")

    async def stop_polling(self) -> None:
        if self._autopilot_task:
            self._autopilot_task.cancel()
            self._autopilot_task = None
        if self._reminder_task:
            self._reminder_task.cancel()
            self._reminder_task = None
        if self._zalo_watcher_task:
            self._zalo_watcher_task.cancel()
            self._zalo_watcher_task = None
        if self.supervisor_app:
            try:
                await self.supervisor_app.updater.stop()
                await self.supervisor_app.stop()
                await self.supervisor_app.shutdown()
            except Exception:
                pass
            self.supervisor_app = None
        if self.app:
            await self.app.updater.stop()
            await self.app.stop()
            await self.app.shutdown()
            self.app = None
