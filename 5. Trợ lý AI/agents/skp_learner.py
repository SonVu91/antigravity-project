"""SketchUp (.skp) Auto-Learner, Fast .skp Catalog Indexer & Safe Zalo All-Files Auto-Archiver.

- Zero Zalo account-ban risk: watches local `ZALO_RECEIVED_DIR` (e.g. `D:\\Zalo_Received`)
  for ALL newly received files (SKP, CAD, 3ds Max, PDF, Office, Images, Archives, etc.).
- Automatically copies & archives every new file into `ZALO_ARCHIVE_DIR\\YYYY-MM\\<category>\\`
  with SHA-256 deduplication and full SQLite tracking (`zalo_archived_files`) so nothing
  is ever lost even when Zalo clears its cache.
- Immediately notifies Telegram for design files (SKP/CAD/3ds Max/PDF) and sends a compact
  digest for image/other batches to avoid spam.
- Provides fast non-intrusive `.skp` catalog indexing (`index_skp_directory`) for `D:\\2026`
  (without hijacking SketchUp) plus on-demand deep learning via SketchUp 2023 Bridge.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from agents.bridge_client import BridgeClient
from agents.llm_router import UnifiedLLMRouter
from memory.db import MemoryStore

BASE_DIR = Path(__file__).resolve().parent.parent
TMP_DIR = BASE_DIR / "tmp"

_SKIP_DIR_NAMES = {
    "cache",
    "filethumb",
    "richthumb",
    "filenoise",
    "zinstant",
    "update",
    "temp",
    "database",
    "__pycache__",
    ".git",
}
_SKIP_EXTENSIONS = {"", ".rescache", ".jxl", ".tmp", ".crdownload", ".part", ".skb", ".lnk", ".ini", ".db"}

_CATEGORY_MAP: dict[str, str] = {
    ".skp": "skp",
    ".dwg": "cad",
    ".dxf": "cad",
    ".max": "max3d",
    ".fbx": "max3d",
    ".obj": "max3d",
    ".3ds": "max3d",
    ".pdf": "pdf",
    ".jpg": "images",
    ".jpeg": "images",
    ".png": "images",
    ".webp": "images",
    ".bmp": "images",
    ".tif": "images",
    ".tiff": "images",
    ".xlsx": "office",
    ".xls": "office",
    ".csv": "office",
    ".docx": "office",
    ".doc": "office",
    ".pptx": "office",
    ".ppt": "office",
    ".txt": "office",
    ".zip": "archives",
    ".rar": "archives",
    ".7z": "archives",
}
_PRIORITY_DESIGN_CATEGORIES = {"skp", "cad", "max3d", "pdf"}


def default_zalo_received_dir() -> Path:
    env_dir = os.getenv("ZALO_RECEIVED_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return Path.home() / "Documents" / "Zalo Received Files"


def default_zalo_archive_dir(watch_dir: Optional[Path] = None) -> Path:
    env_dir = os.getenv("ZALO_ARCHIVE_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    if watch_dir is not None:
        return watch_dir.parent / "Zalo_Archive"
    return Path("D:/Zalo_Archive")


def classify_file_category(path: Path) -> str:
    return _CATEGORY_MAP.get(path.suffix.lower(), "other")


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def index_skp_directory(
    root_dir: str | Path,
    memory: MemoryStore,
    source_group: str = "portfolio",
) -> dict[str, Any]:
    """Fast-index all real `.skp` files under `root_dir` into SQLite without opening SketchUp."""
    root = Path(root_dir)
    if not root.exists():
        return {"ok": False, "error": f"Không tìm thấy thư mục: {root}", "indexed": 0}

    indexed = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.lower() not in _SKIP_DIR_NAMES]
        for fname in filenames:
            low = fname.lower()
            if not low.endswith(".skp") or low.endswith(".skb"):
                continue
            fpath = Path(dirpath) / fname
            try:
                st = fpath.stat()
            except OSError:
                continue
            try:
                rel_parts = fpath.relative_to(root).parts
                proj_name = rel_parts[0] if len(rel_parts) > 1 else root.name
            except ValueError:
                proj_name = fpath.parent.name
            memory.upsert_skp_catalog(
                file_path=str(fpath),
                file_name=fname,
                project_name=proj_name,
                source_group=source_group,
                size_bytes=st.st_size,
                mtime=st.st_mtime,
            )
            indexed += 1
    return {"ok": True, "root": str(root), "indexed": indexed, "stats": memory.get_skp_catalog_stats()}


def _extract_skp_strings_fallback(skp_path: Path) -> dict[str, Any]:
    """Lightweight fallback when SketchUp 2023 is closed: reads UTF-16/ASCII strings from .skp header."""
    raw = skp_path.read_bytes()[:512_000]
    ascii_tokens = re.findall(rb"[A-Za-z0-9_ -]{4,40}", raw)
    keywords = sorted(
        {
            t.decode("ascii", "ignore").strip()
            for t in ascii_tokens
            if any(
                k in t.lower()
                for k in (b"mat_", b"wood", b"an cuong", b"cabinet", b"door", b"wall", b"layer", b"tag")
            )
        }
    )[:30]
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
            "maker",
            f"📦 Em MỘC vừa nhận file SketchUp `{src.name}` (từ {source_label}). Đang trích xuất Tag, Material & quy cách khối để tự học...",
            chat_id,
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
                    "hãy đúc rút ngắn gọn (<1200 ký tự) bằng tiếng Việt (3-5 gạch đầu dòng): "
                    "(1) Cấu trúc Tag/Layer, (2) Danh sách Material chính, (3) Quy cách kích thước tủ/khối nổi bật (mm), "
                    "(4) Đề xuất điểm cần lưu vào quy trình chuẩn SketchUp. Không bịa thông số không có trong dữ liệu."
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
    try:
        st = src.stat()
        memory.upsert_skp_catalog(
            file_path=str(src),
            file_name=src.name,
            project_name=src.parent.name,
            source_group="zalo" if "zalo" in source_label.lower() else "portfolio",
            size_bytes=st.st_size,
            mtime=st.st_mtime,
        )
        memory.mark_skp_learned(str(src), kb_id)
    except OSError:
        pass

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
    """Safe background watcher & auto-archiver for ALL new Zalo received files (0% Zalo ban risk)."""

    def __init__(
        self,
        bridges: BridgeClient,
        router: UnifiedLLMRouter,
        memory: MemoryStore,
        messenger: Any,
        watch_dir: Optional[Path] = None,
        archive_dir: Optional[Path] = None,
        poll_interval_sec: float = 15.0,
    ) -> None:
        self.bridges = bridges
        self.router = router
        self.memory = memory
        self.messenger = messenger
        self.watch_dir = watch_dir or default_zalo_received_dir()
        self.archive_dir = archive_dir or default_zalo_archive_dir(self.watch_dir)
        self.poll_interval_sec = poll_interval_sec
        self._seen: dict[str, float] = {}
        self._initialized: bool = False

    def scan_new_skp_files(self) -> list[Path]:
        """Return newly arrived `.skp` files since last poll (skips existing files on first boot)."""
        if not self.watch_dir.exists():
            return []
        current: dict[str, float] = {}
        for dirpath, dirnames, filenames in os.walk(self.watch_dir):
            dirnames[:] = [d for d in dirnames if d.lower() not in _SKIP_DIR_NAMES]
            for fname in filenames:
                low = fname.lower()
                if not low.endswith(".skp") or low.endswith(".skb"):
                    continue
                p = Path(dirpath) / fname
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

    def _is_archivable_file(self, path: Path) -> bool:
        ext = path.suffix.lower()
        if ext in _SKIP_EXTENSIONS:
            return False
        if path.name.startswith("~$") or path.name.startswith("."):
            return False
        return True

    def _unique_dest_path(self, target_dir: Path, file_name: str) -> Path:
        dest = target_dir / file_name
        if not dest.exists():
            return dest
        stem = Path(file_name).stem
        suffix = Path(file_name).suffix
        idx = 1
        while True:
            cand = target_dir / f"{stem}_{idx}{suffix}"
            if not cand.exists():
                return cand
            idx += 1

    def archive_new_files(self) -> list[dict[str, Any]]:
        """Scan `watch_dir` for all new files, copy to `archive_dir/YYYY-MM/<category>/`, and log in SQLite."""
        if not self.watch_dir.exists():
            return []

        archived_batch: list[dict[str, Any]] = []
        month_bucket = datetime.now().strftime("%Y-%m")

        for dirpath, dirnames, filenames in os.walk(self.watch_dir):
            dirnames[:] = [d for d in dirnames if d.lower() not in _SKIP_DIR_NAMES]
            for fname in filenames:
                src = Path(dirpath) / fname
                if not self._is_archivable_file(src):
                    continue
                try:
                    st = src.stat()
                except OSError:
                    continue
                if st.st_size <= 0:
                    continue
                if self.memory.has_zalo_original_path(str(src), st.st_size):
                    continue

                try:
                    digest = _sha256_file(src)
                except OSError:
                    continue

                category = classify_file_category(src)
                existing = self.memory.get_zalo_file_by_hash(digest)
                if existing:
                    # Same file content already archived -> skip copying duplicate
                    continue

                dest_dir = self.archive_dir / month_bucket / category
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest_path = self._unique_dest_path(dest_dir, src.name)
                try:
                    shutil.copy2(str(src), str(dest_path))
                except OSError:
                    continue

                rec_id = self.memory.add_zalo_archived_file(
                    original_path=str(src),
                    archived_path=str(dest_path),
                    file_name=src.name,
                    extension=src.suffix.lower(),
                    category=category,
                    size_bytes=st.st_size,
                    sha256=digest,
                    notified=True,
                )

                if category == "skp":
                    self.memory.upsert_skp_catalog(
                        file_path=str(dest_path),
                        file_name=dest_path.name,
                        project_name=f"Zalo_{month_bucket}",
                        source_group="zalo",
                        size_bytes=st.st_size,
                        mtime=st.st_mtime,
                    )

                archived_batch.append(
                    {
                        "id": rec_id,
                        "file_name": src.name,
                        "category": category,
                        "extension": src.suffix.lower(),
                        "size_mb": round(st.st_size / (1024 * 1024), 2),
                        "archived_path": str(dest_path),
                    }
                )
        return archived_batch

    async def notify_archived_batch(self, items: list[dict[str, Any]], chat_id: Optional[str] = None) -> None:
        """Notify Telegram immediately for design files (SKP/CAD/MAX/PDF), and send compact digest for others."""
        if not items or not self.messenger:
            return
        priority = [it for it in items if it["category"] in _PRIORITY_DESIGN_CATEGORIES]
        others = [it for it in items if it["category"] not in _PRIORITY_DESIGN_CATEGORIES]

        for it in priority:
            hint = (
                f"\n• Gõ `/learn_skp {Path(it['file_name']).stem}` lúc máy rảnh để em mở SketchUp học sâu."
                if it["category"] == "skp"
                else ""
            )
            await self.messenger.send_message(
                "maker",
                f"📥 Tự động lưu file Zalo [{it['category'].upper()}]: `{it['file_name']}` ({it['size_mb']} MB)\n"
                f"• Kho lưu trữ: `{it['archived_path']}`{hint}",
                chat_id,
            )

        if others:
            by_cat: dict[str, int] = {}
            for it in others:
                by_cat[it["category"]] = by_cat.get(it["category"], 0) + 1
            summary_cats = ", ".join(f"{k}: {v}" for k, v in sorted(by_cat.items()))
            sample_names = ", ".join(f"`{it['file_name']}`" for it in others[:5])
            extra = f" (+{len(others) - 5} file khác)" if len(others) > 5 else ""
            await self.messenger.send_message(
                "maker",
                f"🗂️ Đã tự động lưu {len(others)} file Zalo mới ({summary_cats}) vào `{self.archive_dir}`:\n"
                f"• {sample_names}{extra}\n"
                "• Gõ `/zalo_files` bất kỳ lúc nào để xem & tổng hợp danh sách.",
                chat_id,
            )

    async def run_forever(self) -> None:
        # Ensure watch & archive dirs exist if configured under a normal drive path
        try:
            if not self.watch_dir.exists() and str(self.watch_dir).lower().startswith(("d:\\", "e:\\", "c:\\users\\")):
                self.watch_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        while True:
            try:
                archived = await asyncio.to_thread(self.archive_new_files)
                if archived:
                    await self.notify_archived_batch(archived)
            except Exception:
                pass
            await asyncio.sleep(self.poll_interval_sec)
