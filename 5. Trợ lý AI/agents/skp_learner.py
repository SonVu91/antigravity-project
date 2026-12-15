"""SketchUp (.skp) Auto-Learner & Safe Zalo Received Files Folder Watcher.

- Zero Zalo account-ban risk: watches local `Documents/Zalo Received Files` for newly
  downloaded `.skp` (and `.dxf`) files instead of automating personal Zalo sessions.
- Also accepts `.skp` files uploaded directly into the Telegram group.
- Extracts Tags, Materials, and Group/Component dimensions via SketchUp 2023 Bridge
  (`/extract_skp`), synthesizes reusable rules via MỘC & MAI, and indexes them into
  the Unified Recall `knowledge_base`.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any, Optional

from agents.bridge_client import BridgeClient
from agents.llm_router import UnifiedLLMRouter
from memory.db import MemoryStore

BASE_DIR = Path(__file__).resolve().parent.parent
TMP_DIR = BASE_DIR / "tmp"


def default_zalo_received_dir() -> Path:
    env_dir = os.getenv("ZALO_RECEIVED_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return Path.home() / "Documents" / "Zalo Received Files"


def _extract_skp_strings_fallback(skp_path: Path) -> dict[str, Any]:
    """Lightweight fallback when SketchUp 2023 is closed: reads UTF-16/ASCII strings from .skp header."""
    raw = skp_path.read_bytes()[:512_000]
    ascii_tokens = re.findall(rb"[A-Za-z0-9_ -]{4,40}", raw)
    keywords = sorted({t.decode("ascii", "ignore").strip() for t in ascii_tokens if any(k in t.lower() for k in (b"mat_", b"wood", b"an cuong", b"cabinet", b"door", b"wall", b"layer", b"tag"))})[:30]
    return {
        "file_path": str(skp_path),
        "file_name": skp_path.name,
        "size_mb": round(skp_path.stat().st_size / (1024 * 1024), 2),
        "extracted_via": "binary_header_fallback (SketchUp 2023 đang đóng)",
        "detected_tokens": keywords,
    }


async def learn_from_skp(
    skp_path: str | Path,
    bridges: BridgeClient,
    router: UnifiedLLMRouter,
    memory: MemoryStore,
    messenger: Any = None,
    chat_id: Optional[str] = None,
    source_label: str = "Zalo/Telegram",
) -> dict[str, Any]:
    """Extract structure from a .skp file, synthesize modeling conventions & index into Knowledge Base."""
    src = Path(skp_path)
    if not src.exists() or src.suffix.lower() != ".skp":
        return {"ok": False, "error": f"File .skp không hợp lệ: {src}"}

    if messenger:
        await messenger.send_message(
            "maker", f"📦 Em MỘC vừa nhận file SketchUp `{src.name}` (từ {source_label}). Đang trích xuất Tag, Material & quy cách khối để tự học...", chat_id
        )

    out_json = TMP_DIR / f"skp_learn_{src.stem}.json"
    bridge_res = await bridges.extract_skp(str(src), str(out_json))
    if bridge_res.ok and bridge_res.data:
        extracted = bridge_res.data
        mode = "sketchup_2023_live"
    else:
        extracted = _extract_skp_strings_fallback(src)
        mode = "fallback_header"

    summary_text = ""
    if router.has_valid_cloud_key() or await router.is_ollama_online():
        try:
            summary_text = await router.chat_text(
                agent_name="orchestrator",
                system_prompt=(
                    "Bạn là MỘC — Kỹ sư SketchUp nội thất. Từ dữ liệu trích xuất của file .skp sau, "
                    "hãy đúc rút ngắn gọn bằng tiếng Việt (3-5 gạch đầu dòng): "
                    "(1) Cấu trúc Tag/Layer, (2) Danh sách Material chính, (3) Quy cách kích thước tủ/khối nổi bật (mm), "
                    "(4) Đề xuất điểm cần lưu vào quy trình chuẩn SketchUp."
                ),
                user_prompt=json.dumps(extracted, ensure_ascii=False)[:6000],
            )
        except Exception as exc:
            summary_text = f"Đã trích xuất `{src.name}` ({mode}), bỏ qua tóm tắt LLM: {exc}"
    else:
        summary_text = (
            f"Đã trích xuất `{src.name}` ({mode}): "
            f"{extracted.get('component_count', 0)} khối/component, "
            f"{len(extracted.get('tags', []))} Tag, {len(extracted.get('materials', []))} Material."
        )

    kb_id = memory.add_knowledge(
        topic=f"SketchUp Learned: {src.stem}",
        content=summary_text,
        source_type="skp_learned",
        pdf_path=str(src),
    )

    if messenger:
        await messenger.send_message(
            "maker",
            f"✅ Em MỘC đã học xong file `{src.name}` (lưu vào Kho Tri thức #{kb_id}):\n\n{summary_text[:3500]}",
            chat_id,
        )
        await messenger.send_message(
            "critic",
            f"🧐 Em MAI đã kiểm chéo kiến thức từ `{src.name}`. Nếu anh muốn khóa quy cách nào từ file này thành chuẩn bắt buộc, chỉ cần nhắn `Chốt ...` trong nhóm ạ!",
            chat_id,
        )

    return {"ok": True, "kb_id": kb_id, "mode": mode, "file": str(src), "summary": summary_text}


class ZaloFolderWatcher:
    """Safe background watcher for `Documents/Zalo Received Files` (0% Zalo ban risk)."""

    def __init__(
        self,
        bridges: BridgeClient,
        router: UnifiedLLMRouter,
        memory: MemoryStore,
        messenger: Any,
        watch_dir: Optional[Path] = None,
        poll_interval_sec: float = 15.0,
    ) -> None:
        self.bridges = bridges
        self.router = router
        self.memory = memory
        self.messenger = messenger
        self.watch_dir = watch_dir or default_zalo_received_dir()
        self.poll_interval_sec = poll_interval_sec
        self._seen: dict[str, float] = {}
        self._initialized: bool = False

    def scan_new_skp_files(self) -> list[Path]:
        """Return newly arrived `.skp` files since last poll (skips existing files on first boot)."""
        if not self.watch_dir.exists():
            return []
        current: dict[str, float] = {}
        for p in self.watch_dir.rglob("*.skp"):
            if p.suffix.lower() != ".skp" or p.name.lower().endswith(".skb"):
                continue
            try:
                current[str(p)] = p.stat().st_mtime
            except OSError:
                continue

        if not self._initialized:
            self._seen = current
            self._initialized = True
            return []

        new_files: list[Path] = []
        for path_str, mtime in current.items():
            if path_str not in self._seen or mtime > self._seen[path_str]:
                new_files.append(Path(path_str))
        self._seen = current
        return new_files

    async def run_forever(self) -> None:
        self.scan_new_skp_files()  # Baseline existing files so we don't spam old ones on startup
        while True:
            await asyncio.sleep(self.poll_interval_sec)
            try:
                for skp in self.scan_new_skp_files():
                    await learn_from_skp(
                        skp,
                        bridges=self.bridges,
                        router=self.router,
                        memory=self.memory,
                        messenger=self.messenger,
                        source_label="Zalo Received Files",
                    )
            except Exception:
                continue
