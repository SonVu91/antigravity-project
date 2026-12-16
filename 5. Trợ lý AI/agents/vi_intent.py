"""Vietnamese Command Catalog & 2-Tier Intent Understanding Engine.

Single source of truth for:
1. Curated 15-command Telegram `/` menu (with crisp Vietnamese descriptions) for both MỘC and LAN bots + Web UI.
2. Tier 1 (0ms): Accent-insensitive normalization + interior-design abbreviation/slang & voice-to-text typo expansion
   + deterministic high-confidence intent routing.
3. Tier 2 (LLM): Context-aware Vietnamese Intent Classifier reading the last 6-8 messages from chat history,
   with confidence-gated 1-tap confirmation for ambiguous (< 0.80) or heavy/mutating actions.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from agents.workspace_tools import strip_accents

# ---------------------------------------------------------------------------
# Curated 15-command Vietnamese menu (mobile-friendly, ordered by frequency)
# Telegram rules: command 1-32 lowercase [a-z0-9_], description 3-256 chars.
# ---------------------------------------------------------------------------
VI_COMMAND_CATALOG: tuple[tuple[str, str, str], ...] = (
    ("reports", "Xem & duyệt danh sách báo cáo PDF (1 chạm)", "Báo cáo & Tiến độ"),
    ("status", "Kiểm tra trạng thái hệ thống, AI & kết nối 3D", "Báo cáo & Tiến độ"),
    ("playbooks", "Xem kho quy chuẩn CNC đã đúc kết (100/100)", "Báo cáo & Tiến độ"),
    ("study_start", "Bắt đầu / tiếp tục phiên học & chấm chéo MỘC-MAI", "Học sâu & Dữ liệu"),
    ("study_add", "Thêm chủ đề mới vào hàng đợi học CNC", "Học sâu & Dữ liệu"),
    ("study_queue", "Xem hàng đợi các chủ đề đang chờ học", "Học sâu & Dữ liệu"),
    ("learn_cad_max", "Học sâu file CAD (.dwg/.dxf) & 3ds Max (.max)", "Học sâu & Dữ liệu"),
    ("learn_skp", "Học sâu file SketchUp (.skp) trong kho dự án", "Học sâu & Dữ liệu"),
    ("zalo_files", "Xem file khách gửi tự động gom từ Zalo", "Học sâu & Dữ liệu"),
    ("steer", "Chỉ đạo chỉnh hướng giữa chừng cho MỘC & MAI", "Điều phối"),
    ("stop_task", "Dừng ngay tác vụ đang chạy & lưu checkpoint", "Điều phối"),
    ("mode", "Đổi chế độ quản lý của LAN (giám sát/tự học/im lặng)", "Điều phối"),
    ("ping3d", "Kiểm tra kết nối SketchUp 2023 & 3ds Max 2023", "Dựng 3D & CAD"),
    ("massing", "Dựng khối 3D tự động từ mặt bằng CAD đã đọc", "Dựng 3D & CAD"),
    ("help", "Xem hướng dẫn đầy đủ toàn bộ 25 lệnh & mẹo chat", "Trợ giúp"),
)

# Extra commands still supported via slash or /help (not cluttering the 15-item mobile picker)
EXTRA_COMMANDS_HELP: tuple[tuple[str, str], ...] = (
    ("cad_read", "Đọc bản vẽ DXF/DWG mẫu hoặc theo đường dẫn"),
    ("learn_portfolio", "Quét nhanh toàn bộ kho dự án D:\\2026"),
    ("study_pause", "Tạm dừng hàng đợi học sau khi xong bài hiện tại"),
    ("tasks", "Xem danh sách đầu việc cần làm"),
    ("memory", "Xem nhanh trí nhớ & quy tắc xưởng đã chốt"),
    ("skills", "Xem danh sách kỹ năng (skills) AI đã tự tạo"),
    ("testbox_su", "Vẽ khối hộp test trực tiếp trên SketchUp"),
    ("testbox_max", "Vẽ khối hộp test trực tiếp trên 3ds Max"),
    ("boss", "Gọi trực tiếp Quản lý LAN kiểm tra dữ liệu thật"),
    ("stop_bot", "Tắt hoàn toàn tiến trình bot trợ lý"),
)

# ---------------------------------------------------------------------------
# Vietnamese interior-design abbreviations & common voice-to-text fixes
# ---------------------------------------------------------------------------
_SLANG_WORD_MAP: dict[str, str] = {
    "tb": "tủ bếp",
    "ta": "tủ áo",
    "tqa": "tủ quần áo",
    "mb": "mặt bằng",
    "md": "mặt đứng",
    "mc": "mặt cắt",
    "kt": "kịch trần",
    "cc": "chung cư",
    "np": "nhà phố",
    "bt": "biệt thự",
    "pkh": "phòng khách",
    "pk": "phòng khách",
    "pn": "phòng ngủ",
    "su": "sketchup",
    "skp": "sketchup",
    "bc": "báo cáo",
    "td": "tiến độ",
    "qc": "quy chuẩn",
    "nc": "nesting cnc",
    "nt": "nội thất",
    "kh": "khách hàng",
    "vt": "vật liệu",
    "vl": "vật liệu",
    "kth": "kích thước",
    "pb": "phủ bì",
    "ll": "lọt lòng",
    "dc": "được",
    "đc": "được",
    "ko": "không",
    "k": "không",
    "khong": "không",
    "ok": "đồng ý",
    "oke": "đồng ý",
    "okie": "đồng ý",
    "cx": "cũng",
    "vs": "với",
    "mn": "mọi người",
    "ae": "anh em",
    "trc": "trước",
    "bh": "bây giờ",
    "h": "giờ",
}

_VOICE_TYPO_FIXES: tuple[tuple[str, str], ...] = (
    ("ai là đúng", "cho đến khi đúng"),
    ("báo cao", "báo cáo"),
    ("tiên độ", "tiến độ"),
    ("tiến đồ", "tiến độ"),
    ("tủ bép", "tủ bếp"),
    ("tu bep", "tủ bếp"),
    ("tu ao", "tủ áo"),
    ("bao cao", "báo cáo"),
    ("tien do", "tiến độ"),
    ("dung lai", "dừng lại"),
    ("ngung lai", "ngừng lại"),
    ("hoc tiep", "học tiếp"),
    ("hoc sau", "học sâu"),
    ("quy chuan", "quy chuẩn"),
    ("mat bang", "mặt bằng"),
    ("du an", "dự án"),
    ("cong trinh", "công trình"),
    ("kich tran", "kịch trần"),
    ("phu kien", "phụ kiện"),
    ("khe ho", "khe hở"),
    ("dan canh", "dán cạnh"),
)


def normalize_vietnamese_input(text: str) -> str:
    """Expand interior-design abbreviations and fix common voice-to-text typos while preserving paths/numbers."""
    raw = (text or "").strip()
    if not raw:
        return ""
    out = raw
    # Apply phrase-level voice typo fixes (case-insensitive)
    for wrong, right in _VOICE_TYPO_FIXES:
        out = re.sub(re.escape(wrong), right, out, flags=re.IGNORECASE)

    # Expand standalone slang tokens (skip Windows paths / URLs / tokens with dots or slashes)
    def _replace_tok(match: re.Match[str]) -> str:
        tok = match.group(0)
        low = tok.lower()
        if low in _SLANG_WORD_MAP:
            return _SLANG_WORD_MAP[low]
        return tok

    # Only replace standalone alphabetic tokens not touching : \ / . _ -
    out = re.sub(r"(?<![:\\/._\-0-9A-Za-zÀ-ỹ])[A-Za-zÀ-ỹ]{1,5}(?![:\\/._\-0-9A-Za-zÀ-ỹ])", _replace_tok, out)
    return out


def fold_vi(text: str) -> str:
    """Lowercase + accent-stripped form for resilient Vietnamese matching."""
    return re.sub(r"\s+", " ", strip_accents(normalize_vietnamese_input(text)).lower()).strip()


# ---------------------------------------------------------------------------
# Structured Intent Result
# ---------------------------------------------------------------------------
HEAVY_OR_MUTATING_INTENTS = frozenset({
    "learn_cad_max",
    "learn_skp",
    "learn_portfolio",
    "stop_task",
    "build_3d",
})

SAFE_READ_INTENTS = frozenset({
    "view_reports",
    "progress_report",
    "status",
    "playbooks",
    "study_queue",
    "zalo_files",
    "project_analysis",
    "help",
})


@dataclass
class IntentDecision:
    intent: str                      # e.g. view_reports, progress_report, learn_cad_max, stop_task, chat, ...
    confidence: float                # 0.0 .. 1.0
    summary_vi: str                  # 1-line human-readable Vietnamese summary of understood intent
    normalized_text: str             # expanded Vietnamese text
    needs_confirm: bool = False      # True if confidence < 0.80 or heavy/mutating action
    tier: str = "tier1"              # "tier1" (instant) or "tier2" (LLM)
    params: dict[str, Any] = field(default_factory=dict)


# Tier 1 accent-insensitive patterns: (intent, patterns, summary_vi, is_heavy)
_TIER1_RULES: tuple[tuple[str, tuple[str, ...], str, bool], ...] = (
    (
        "stop_task",
        (
            "dung lai", "dung hoc", "ngung hoc", "ngung lai", "tam dung", "tam dung tat ca",
            "dung tat ca", "dung het", "huy phien", "huy di", "thoi khong lam nua",
            "thoi khong hoc", "stop task", "dung viec",
        ),
        "Tạm dừng tất cả việc đang chạy & tạm tắt chế độ tự điều phối của Lan (lưu checkpoint)",
        False,
    ),
    (
        "resume_all",
        (
            "bat dau lai", "chay tiep", "tiep tuc lam viec", "tiep tuc tat ca",
            "lam tiep di", "chay lai tat ca", "khoi dong lai cong viec", "bat lai tu dong",
        ),
        "Bật lại chế độ tự điều phối của Lan và chạy tiếp tất cả đầu việc còn lại",
        False,
    ),
    (
        "view_reports",
        (
            "xem bao cao", "bao cao cho duyet", "duyet bao cao", "danh sach bao cao",
            "cac bao cao", "bao cao nao", "mo bao cao", "gui bao cao", "kiem tra bao cao",
            "xem cac file bao cao", "xem file pdf", "bang tong hop bao cao", "tong hop bao cao",
            "duyet het bao cao", "duyet tat ca bao cao", "xem tat ca bao cao", "toan bo bao cao",
        ),
        "Mở bảng tổng hợp toàn bộ báo cáo để duyệt 1 lần hoặc từng báo cáo (/reports)",
        False,
    ),
    (
        "progress_report",
        (
            "den dau roi", "toc do hoc", "tien do", "dang lam gi", "da hoc duoc gi",
            "kiem tra tien do", "bao cao tien do", "lam viec nhu the nao", "lam den dau",
            "hom nay lam duoc gi", "doi ngu lam gi roi", "hai em lam den dau", "2 em lam den dau",
        ),
        "Xem báo cáo tiến độ thật của đội ngũ MỘC & MAI",
        False,
    ),
    (
        "status",
        (
            "trang thai he thong", "check he thong", "kiem tra he thong", "bot co song khong",
            "ket noi 3d", "check trang thai",
        ),
        "Kiểm tra trạng thái hệ thống, AI & kết nối 3D (/status)",
        False,
    ),
    (
        "playbooks",
        (
            "xem playbook", "xem quy chuan", "kho quy chuan", "quy chuan da chot",
            "tieu chuan da chot", "xem tieu chuan",
        ),
        "Xem kho quy chuẩn CNC đã đúc kết (/playbooks)",
        False,
    ),
    (
        "study_queue",
        (
            "hang doi hoc", "danh sach hoc", "bai nao dang cho", "chu de cho hoc",
        ),
        "Xem danh sách chủ đề trong hàng đợi học (/study_queue)",
        False,
    ),
    (
        "zalo_files",
        (
            "file zalo", "khach gui zalo", "xem zalo", "thu muc zalo", "tai lieu zalo",
        ),
        "Xem danh sách file khách gửi từ Zalo (/zalo_files)",
        False,
    ),
    (
        "learn_cad_max",
        (
            "hoc sau cad", "hoc cad va max", "hoc cad max", "doc file dwg", "doc file max",
            "quet cad va 3ds max", "hoc sau 3ds max", "hoc sau dwg",
        ),
        "Chạy học sâu file CAD (.dwg/.dxf) & 3ds Max (.max) (/learn_cad_max)",
        True,
    ),
    (
        "learn_skp",
        (
            "hoc sau skp", "hoc sau sketchup", "hoc file sketchup", "quet file skp",
        ),
        "Chạy học sâu các file SketchUp (.skp) (/learn_skp)",
        True,
    ),
    (
        "learn_portfolio",
        (
            "quet kho du an", "hoc kho du an", "quet thu muc 2026", "hoc toan bo du an",
        ),
        "Quét nhanh toàn bộ kho dự án thiết kế (/learn_portfolio)",
        True,
    ),
    (
        "help",
        (
            "so lenh", "danh sach lenh", "co nhung lenh nao", "huong dan su dung", "xem lenh",
        ),
        "Xem sổ lệnh đầy đủ kèm chú thích tiếng Việt (/help)",
        False,
    ),
)


_TIER1_MAX_CHARS = 90   # beyond this a message is treated as discussion, not a command
_TIER2_MAX_CHARS = 200  # don't spend an LLM call classifying long technical messages


def classify_tier1_instant(text: str) -> Optional[IntentDecision]:
    """Tier 1: Instant (0ms) accent-insensitive & interior-slang Vietnamese intent detection."""
    norm = normalize_vietnamese_input(text)
    folded = fold_vi(text)
    if not folded or len(folded) > _TIER1_MAX_CHARS:
        return None  # long messages are substantive discussion, not commands (avoids hijacking e.g. 'dung lai o khe 2mm ...')

    for intent, triggers, summary_vi, is_heavy in _TIER1_RULES:
        if any(t in folded for t in triggers):
            return IntentDecision(
                intent=intent,
                confidence=0.95,
                summary_vi=summary_vi,
                normalized_text=norm,
                needs_confirm=is_heavy,
                tier="tier1",
            )
    return None


_TIER2_ALLOWED_INTENTS = (
    "view_reports",
    "progress_report",
    "status",
    "playbooks",
    "study_queue",
    "zalo_files",
    "learn_cad_max",
    "learn_skp",
    "learn_portfolio",
    "stop_task",
    "steer",
    "study_start",
    "build_3d",
    "project_analysis",
    "help",
    "chat",
)


async def classify_vietnamese_intent(
    text: str,
    router: Any = None,
    recent_history: Optional[list[dict[str, Any]]] = None,
) -> IntentDecision:
    """2-Tier Vietnamese Intent Router: Tier 1 instant -> Tier 2 context-aware LLM fallback."""
    norm = normalize_vietnamese_input(text)

    # Tier 1: Instant 0ms match
    t1 = classify_tier1_instant(text)
    if t1 is not None:
        return t1

    # If no LLM available (offline / test) or the message is long technical discussion, treat as chat
    if router is None or len(norm) > _TIER2_MAX_CHARS:
        return IntentDecision(
            intent="chat",
            confidence=0.85,
            summary_vi="Trao đổi kỹ thuật nội thất / hỏi đáp tự nhiên",
            normalized_text=norm,
            needs_confirm=False,
            tier="tier1",
        )

    try:
        has_llm = router.has_valid_cloud_key() or await router.is_ollama_online()
    except Exception:
        has_llm = False

    if not has_llm:
        return IntentDecision(
            intent="chat",
            confidence=0.85,
            summary_vi="Trao đổi kỹ thuật nội thất / hỏi đáp tự nhiên",
            normalized_text=norm,
            needs_confirm=False,
            tier="tier1",
        )

    # Tier 2: Context-aware LLM Intent Classifier (reads last 6-8 turns)
    hist_lines: list[str] = []
    for item in (recent_history or [])[-8:]:
        role = "Anh" if item.get("role") == "user" else "Trợ lý"
        content = str(item.get("content", "")).strip().replace("\n", " ")[:180]
        if content:
            hist_lines.append(f"- {role}: {content}")
    hist_block = "\n".join(hist_lines) if hist_lines else "(Chưa có lịch sử gần đây)"

    sys_prompt = (
        "Bạn là bộ phân loại ý định (Vietnamese Intent Router) cho hệ thống Trợ lý Thiết kế Nội thất AI.\n"
        "Đọc tin nhắn của anh (có thể không dấu, viết tắt ngành nội thất hoặc nối tiếp hội thoại trước) và trả về DUY NHẤT 1 JSON object hợp lệ:\n"
        '{"intent": "<1 trong các mã bên dưới>", "confidence": 0.0-1.0, "summary_vi": "<tóm tắt 1 câu ngắn gọn tiếng Việt ý anh muốn làm>"}\n'
        f"Các mã intent hợp lệ: {', '.join(_TIER2_ALLOWED_INTENTS)}.\n"
        "Quy tắc:\n"
        "- Nếu là hỏi đáp/trao đổi kỹ thuật thông thường, chọn `chat`.\n"
        "- Chỉ chọn `learn_cad_max`, `learn_skp`, `learn_portfolio`, `stop_task`, `build_3d` khi anh thực sự muốn kích hoạt hành động đó.\n"
        "- Nếu câu nói ngắn/mơ hồ nhưng có thể đoán từ lịch sử hội thoại, đặt confidence từ 0.55 đến 0.78 để hệ thống hỏi xác nhận 1 chạm."
    )
    user_prompt = (
        f"Lịch sử 6-8 tin gần nhất:\n{hist_block}\n\n"
        f"Tin nhắn gốc của anh: {text}\n"
        f"Sau khi chuẩn hóa từ viết tắt: {norm}"
    )

    try:
        raw = await router.chat_text(
            agent_name="zalo_watcher",  # fast/cheap tier (qwen2.5:7b local / "fast" cloud tier)
            system_prompt=sys_prompt,
            user_prompt=user_prompt,
        )
        m = re.search(r"\{.*\}", raw or "", flags=re.DOTALL)
        if m:
            data = json.loads(m.group(0))
            intent = str(data.get("intent", "chat")).strip()
            if intent not in _TIER2_ALLOWED_INTENTS:
                intent = "chat"
            conf = float(data.get("confidence", 0.75))
            conf = max(0.0, min(1.0, conf))
            summary_vi = str(data.get("summary_vi", "")).strip() or "Thực hiện yêu cầu của anh"
            needs_confirm = (intent != "chat") and (conf < 0.80 or intent in HEAVY_OR_MUTATING_INTENTS)
            return IntentDecision(
                intent=intent,
                confidence=conf,
                summary_vi=summary_vi,
                normalized_text=norm,
                needs_confirm=needs_confirm,
                tier="tier2",
            )
    except Exception:
        pass

    return IntentDecision(
        intent="chat",
        confidence=0.80,
        summary_vi="Trao đổi kỹ thuật nội thất / hỏi đáp tự nhiên",
        normalized_text=norm,
        needs_confirm=False,
        tier="tier2",
    )


def format_vietnamese_command_guide() -> str:
    """Format a clean, grouped Vietnamese command reference for Telegram /help."""
    groups: dict[str, list[tuple[str, str]]] = {}
    for cmd, desc, grp in VI_COMMAND_CATALOG:
        groups.setdefault(grp, []).append((cmd, desc))

    lines = ["📖 **SỔ LỆNH TIẾNG VIỆT (15 lệnh nhanh trong menu `/`)**"]
    for grp, items in groups.items():
        lines.append(f"\n**{grp}:**")
        for cmd, desc in items:
            lines.append(f"• `/{cmd}` — {desc}")

    lines.append("\n**Lệnh kỹ thuật bổ sung (vẫn dùng được bằng `/`):**")
    for cmd, desc in EXTRA_COMMANDS_HELP:
        lines.append(f"• `/{cmd}` — {desc}")

    lines.append(
        "\n💡 **Mẹo giao tiếp tự nhiên:** Anh không cần nhớ lệnh — cứ nhắn tiếng Việt bình thường "
        "(kể cả không dấu hay viết tắt như `tb`=tủ bếp, `ta`=tủ áo, `mb`=mặt bằng, `bc`=báo cáo, `td`=tiến độ), "
        "em tự hiểu ý và hỏi xác nhận 1 chạm nếu là tác vụ nặng ạ!"
    )
    return "\n".join(lines)
