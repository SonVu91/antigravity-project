"""Hermes/Mem0-inspired Self-Evolving Markdown Core Memory (USER.md & MEMORY.md).

Stored directly inside `get_memory_root()` (e.g. G:\\My Drive\\Antigravity_AI_Memory\\)
so the user can view/edit their design DNA, preferences, and learned lessons directly
in Google Drive, while MỘC / MAI / LAN load them with zero latency on every turn.

Safety rule:
- Soft preferences (style, communication, workflow habits) -> auto-saved into USER.md / MEMORY.md.
- Hard CNC manufacturing rule changes (board thickness, door gaps, edge-band, hardware) ->
  recorded as `[CHỜ DUYỆT]` and returned for 1-tap Telegram Boss confirmation before locking.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from memory.db import MemoryStore, get_memory_root

_DEFAULT_USER_MD = """# USER.md — Hồ sơ Gu Thiết Kế & Chuẩn Xưởng Của Anh

## 1. Phong cách giao tiếp
- Xưng hô: Trợ lý xưng `em` (Mộc / Mai / Lan), gọi `anh`.
- Trả lời thẳng vào việc, ngắn gọn, có số liệu mm cụ thể, không mở đầu rập khuôn.
- Hiểu tiếng Việt tự nhiên, không dấu và từ viết tắt ngành nội thất (`tb`=tủ bếp, `ta`=tủ áo, `mb`=mặt bằng, `kt`=kịch trần, `bc`=báo cáo, `td`=tiến độ).

## 2. Chuẩn sản xuất CNC xưởng (ĐÃ CHỐT)
- Ván thùng: MDF lõi xanh chống ẩm An Cường dày **17mm** (khoang chậu rửa khuyến nghị nhựa Picomat/WPB 17-18mm).
- Ván cánh: **17mm** (Melamine) hoặc **18mm** (Acrylic/Laminate).
- Hậu tủ: **9mm** lồng rãnh lùi **10mm**.
- Chỉ dán cạnh: **1mm** (trừ cắt 2mm/chiều) hoặc **2mm** (trừ cắt 4mm/chiều); dán chỉ **trước** khi lắp ghép thùng.
- Khe hở cánh chuẩn: **2mm** (trừ đi khỏi phủ bì; trùm ngoài mép trái 1.5mm + giữa 2mm + mép phải 1.5mm).
- CNC Nesting: dao cắt 6-8mm -> khoảng cách chi tiết tối thiểu **>= 10mm**.
- Phụ kiện tin dùng: Blum, Hafele, Eurogold.
- Công cụ thiết kế chính: AutoCAD 2022, SketchUp 2023 + ABF, 3ds Max 2023 + Chaos Corona.

## 3. Sở thích & Thói quen cá nhân (Tự cập nhật)
"""

_DEFAULT_MEMORY_MD = """# MEMORY.md — Nhật ký Bài học Kỹ thuật & Kinh nghiệm Thực chiến

## 1. Quy tắc chống sai số báo cáo & bản vẽ
- Luôn kiểm toán cộng dồn kích thước (sai số <= 1.0mm, mục tiêu 0.0mm) trước khi xuất PDF.
- Tủ bếp chữ L bắt buộc có đố góc chết (L-corner filler) 50-70mm để tránh va tay nắm.
- Tường xây thực tế VN lệch 5-15mm -> luôn bố trí nẹp bù tường (scribe filler 30-50mm, cắt bù 5-15mm).
- Khi dựng 3D SketchUp: chụp đủ 2 góc nhìn (Phối cảnh + Mặt đứng) để MAI Vision soi lỗi tối đa 5 vòng.

## 2. Bài học rút ra từ thực tế dự án (Tự cập nhật)
"""

_CNC_HARD_RULE_KEYWORDS = (
    "ván ", "van ", "17mm", "18mm", "9mm", "khe hở", "khe ho", "chỉ dán", "chi dan",
    "nesting", "dao cắt", "dao cat", "rãnh hậu", "ranh hau", "bản lề", "ban le",
    "ray trượt", "ray truot", "blum", "hafele", "eurogold", "picomat", "chân đế",
    "phào trần", "góc chết", "scribe", "lọt lòng", "phủ bì",
)

_PREFERENCE_TRIGGERS = (
    "từ sau nhớ", "tu sau nho", "từ nay", "tu nay", "anh thích", "anh thich",
    "anh quen", "luôn dùng", "luon dung", "mặc định", "mac dinh", "ưu tiên", "uu tien",
    "nhớ giúp anh", "nho giup anh", "đừng dùng", "dung dung", "khong dung",
)


class CoreMarkdownMemory:
    """Manages USER.md and MEMORY.md in the synced memory root directory."""

    def __init__(self, root_dir: Optional[Path | str] = None) -> None:
        self.root_dir = Path(root_dir) if root_dir is not None else get_memory_root()
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.user_md_path = self.root_dir / "USER.md"
        self.memory_md_path = self.root_dir / "MEMORY.md"
        self.ensure_initialized()

    def ensure_initialized(self) -> None:
        if not self.user_md_path.exists():
            self.user_md_path.write_text(_DEFAULT_USER_MD.strip() + "\n", encoding="utf-8")
        if not self.memory_md_path.exists():
            self.memory_md_path.write_text(_DEFAULT_MEMORY_MD.strip() + "\n", encoding="utf-8")

    def read_user_md(self) -> str:
        self.ensure_initialized()
        return self.user_md_path.read_text(encoding="utf-8", errors="replace")

    def read_memory_md(self) -> str:
        self.ensure_initialized()
        return self.memory_md_path.read_text(encoding="utf-8", errors="replace")

    def build_prompt_context(self, max_chars: int = 1600) -> str:
        """Zero-latency core memory block injected into MỘC / MAI / LAN system prompts."""
        u_txt = self.read_user_md().strip()
        m_txt = self.read_memory_md().strip()
        combined = f"=== USER.md (Chuẩn xưởng & Gu của anh) ===\n{u_txt}\n\n=== MEMORY.md (Bài học tích lũy) ===\n{m_txt}"
        if len(combined) <= max_chars:
            return combined
        suffix = "\n...(xem thêm trong USER.md / MEMORY.md)"
        keep = max(0, max_chars - len(suffix))
        return combined[:keep] + suffix if keep > 0 else combined[:max_chars]

    def _append_unique_bullet(self, path: Path, bullet: str) -> bool:
        existing = path.read_text(encoding="utf-8", errors="replace")
        norm_new = re.sub(r"\s+", " ", bullet.strip().lower())
        for line in existing.splitlines():
            if norm_new in re.sub(r"\s+", " ", line.strip().lower()):
                return False
        stamp = datetime.now().strftime("%Y-%m-%d")
        entry = f"- [{stamp}] {bullet.strip()}\n"
        with open(path, "a", encoding="utf-8") as f:
            if existing and not existing.endswith("\n"):
                f.write("\n")
            f.write(entry)
        return True

    def record_lesson(self, lesson: str) -> bool:
        """Append a distilled technical lesson to MEMORY.md (deduplicated)."""
        return self._append_unique_bullet(self.memory_md_path, lesson)

    def record_preference(self, pref: str) -> bool:
        """Append a soft user preference/habit directly to USER.md (deduplicated)."""
        return self._append_unique_bullet(self.user_md_path, pref)

    def approve_cnc_rule(self, rule_text: str) -> bool:
        """Lock an approved CNC workshop standard into USER.md (replacing any [CHỜ DUYỆT] marker)."""
        clean = rule_text.replace("[CHỜ DUYỆT]", "").strip()
        return self._append_unique_bullet(self.user_md_path, f"[ĐÃ CHỐT] {clean}")

    def extract_from_chat_turn(
        self,
        user_text: str,
        memory_store: Optional[MemoryStore] = None,
    ) -> dict[str, Any]:
        """Mem0-style automatic extraction from natural Vietnamese chat turns.

        Returns:
          {
            "captured": bool,
            "kind": "soft_preference" | "cnc_rule_pending" | "none",
            "entry": str,
            "approval_id": Optional[str],
          }
        """
        raw = (user_text or "").strip()
        if len(raw) < 10 or raw.startswith("/"):
            return {"captured": False, "kind": "none", "entry": "", "approval_id": None}

        low = raw.lower()
        if not any(t in low for t in _PREFERENCE_TRIGGERS):
            return {"captured": False, "kind": "none", "entry": "", "approval_id": None}

        is_hard_cnc = any(k in low for k in _CNC_HARD_RULE_KEYWORDS)
        if is_hard_cnc:
            approval_id = None
            if memory_store is not None:
                approval_id = f"cnc_{uuid.uuid4().hex[:8]}"
                memory_store.save_approval(
                    approval_id=approval_id,
                    approval_type="cnc_rule_md",
                    payload={"title": raw[:60], "content": raw, "scope": "cnc_standard"},
                )
            self._append_unique_bullet(self.user_md_path, f"[CHỜ DUYỆT] {raw}")
            return {
                "captured": True,
                "kind": "cnc_rule_pending",
                "entry": raw,
                "approval_id": approval_id,
            }

        added = self.record_preference(raw)
        return {
            "captured": added,
            "kind": "soft_preference" if added else "none",
            "entry": raw if added else "",
            "approval_id": None,
        }
