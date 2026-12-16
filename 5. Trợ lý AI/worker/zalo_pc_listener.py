"""Hardened Read-Only Zalo PC Windows UI Automation Listener.

Security invariants:
1. STRICT PROCESS ISOLATION: Only inspects windows whose executable basename is strictly `zalo.exe`.
   Never touches Chrome, Edge, password managers, banking apps, or any other process.
2. STRICT WHITELIST AT PC EDGE: Only forwards messages whose chat/group title matches `ZALO_PC_WHITELIST`
   (default: `3s,3s decor`). Everything else is dropped locally on the PC and never leaves the machine.
3. 100% READ-ONLY: Never clicks, types, focuses, or sends messages inside Zalo.exe.
"""
from __future__ import annotations

import asyncio
import ctypes
import hashlib
import logging
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

DEFAULT_ZALO_PC_WHITELIST = ("3s", "3s decor")
ALLOWED_PROCESS_BASENAME = "zalo.exe"


def _fold_text(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped.replace("đ", "d").replace("Đ", "D")).strip().lower()


def is_allowed_zalo_process(exe_path_or_name: str) -> bool:
    """Strict process isolation check: returns True ONLY for `zalo.exe`."""
    if not exe_path_or_name:
        return False
    basename = Path(exe_path_or_name.replace("\\", "/")).name.strip().lower()
    return basename == ALLOWED_PROCESS_BASENAME


def parse_zalo_pc_whitelist(raw: Optional[str] = None) -> list[str]:
    source = raw if raw is not None else os.getenv("ZALO_PC_WHITELIST", "")
    items = [p.strip() for p in source.split(",") if p.strip()]
    return items if items else list(DEFAULT_ZALO_PC_WHITELIST)


def matches_zalo_pc_whitelist(chat_title: str, whitelist: list[str]) -> bool:
    """Return True ONLY if chat_title matches at least one configured whitelist keyword."""
    if not chat_title or not whitelist:
        return False
    folded_title = _fold_text(chat_title)
    for pat in whitelist:
        folded_pat = _fold_text(pat)
        if not folded_pat:
            continue
        # Match as phrase or token substring (e.g. '3s', '3s decor')
        if folded_pat in folded_title:
            return True
    return False


@dataclass(frozen=True)
class ZaloPcSnapshotItem:
    chat_title: str
    content: str
    sender_name: str = ""


def _get_process_image_name_win32(pid: int) -> str:
    if sys.platform != "win32" or pid <= 0:
        return ""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf_len = ctypes.c_ulong(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def enumerate_zalo_window_handles() -> list[int]:
    """Return HWNDs belonging EXCLUSIVELY to verified `Zalo.exe` processes."""
    if sys.platform != "win32":
        return []
    try:
        import win32gui
        import win32process
    except ImportError:
        return []

    handles: list[int] = []

    def _callback(hwnd: int, _extra: Any) -> bool:
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            exe_path = _get_process_image_name_win32(pid)
            if is_allowed_zalo_process(exe_path):
                handles.append(hwnd)
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(_callback, None)
    except Exception as exc:
        logger.debug("EnumWindows failed: %s", exc)
    return handles


def extract_texts_from_zalo_hwnd(hwnd: int, max_nodes: int = 350) -> list[str]:
    """Read-only walk of a verified Zalo.exe window via Windows UI Automation."""
    if sys.platform != "win32":
        return []
    try:
        import uiautomation as auto
    except ImportError:
        return []

    texts: list[str] = []
    try:
        with auto.UIAutomationInitializerInThread():
            root = auto.ControlFromHandle(hwnd)
            if not root:
                return []
            stack = [(root, 0)]
            visited = 0
            while stack and visited < max_nodes:
                ctrl, depth = stack.pop()
                visited += 1
                try:
                    name = (ctrl.Name or "").strip()
                    if name and len(name) >= 2:
                        texts.append(name)
                    if depth < 8:
                        children = ctrl.GetChildren()
                        for ch in reversed(children[:40]):
                            stack.append((ch, depth + 1))
                except Exception:
                    continue
    except Exception as exc:
        logger.debug("UIAutomation read skipped for hwnd %s: %s", hwnd, exc)
    return texts


def parse_zalo_ui_texts_to_items(texts: list[str], whitelist: list[str]) -> list[ZaloPcSnapshotItem]:
    """Extract whitelisted (chat_title, preview_or_message) pairs from read-only Zalo UI texts."""
    items: list[ZaloPcSnapshotItem] = []
    cleaned = [re.sub(r"\s+", " ", t).strip() for t in texts if t and t.strip()]
    for idx, line in enumerate(cleaned):
        if not matches_zalo_pc_whitelist(line, whitelist):
            continue
        # Look ahead 1..3 adjacent UI labels for message preview / content
        for offset in (1, 2, 3):
            if idx + offset >= len(cleaned):
                break
            candidate = cleaned[idx + offset]
            if len(candidate) < 4:
                continue
            # Skip timestamps like "10:25", "5 phút", "Hôm qua"
            if re.match(r"^(\d{1,2}:\d{2}|\d+\s*(phút|giờ|ngày)|hôm qua|vừa xong)$", candidate, flags=re.IGNORECASE):
                continue
            if candidate.startswith("Bạn:") or candidate.startswith("You:"):
                break
            if matches_zalo_pc_whitelist(candidate, whitelist):
                break
            items.append(ZaloPcSnapshotItem(chat_title=line[:180], content=candidate[:2000]))
            break
    return items


class ZaloPcListener:
    """Background Read-Only listener embedded inside CloudWorkerAgent."""

    def __init__(
        self,
        cloud_url: Optional[str] = None,
        ingest_token: Optional[str] = None,
        whitelist: Optional[list[str]] = None,
        poll_interval_sec: float = 15.0,
        enabled: Optional[bool] = None,
    ) -> None:
        self.cloud_url = (cloud_url or os.getenv("CLOUD_CONTROL_PLANE_URL", "")).strip().rstrip("/")
        self.ingest_token = (ingest_token or os.getenv("ZALO_INGEST_TOKEN", "")).strip()
        self.whitelist = whitelist if whitelist is not None else parse_zalo_pc_whitelist()
        self.poll_interval_sec = max(1.0, float(os.getenv("ZALO_PC_POLL_INTERVAL_SEC", poll_interval_sec)))
        if enabled is None:
            env_flag = os.getenv("ZALO_PC_LISTENER_ENABLED", "false").strip().lower()
            self.enabled = env_flag in ("1", "true", "yes", "on")
        else:
            self.enabled = enabled
        self._seen_hashes: set[str] = set()

    def is_ready(self) -> bool:
        return bool(self.enabled and self.cloud_url and self.ingest_token and self.whitelist)

    def _local_hash(self, item: ZaloPcSnapshotItem) -> str:
        raw = f"{_fold_text(item.chat_title)}|{_fold_text(item.content)}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    async def scan_and_forward_once(
        self,
        client: Optional[httpx.AsyncClient] = None,
        override_items: Optional[list[ZaloPcSnapshotItem]] = None,
    ) -> int:
        if not self.is_ready():
            return 0

        if override_items is not None:
            candidates = override_items
        else:
            handles = await asyncio.to_thread(enumerate_zalo_window_handles)
            candidates = []
            for hwnd in handles:
                texts = await asyncio.to_thread(extract_texts_from_zalo_hwnd, hwnd)
                candidates.extend(parse_zalo_ui_texts_to_items(texts, self.whitelist))

        forwarded = 0
        for item in candidates:
            # Double-enforce strict whitelist at the outbound boundary
            if not matches_zalo_pc_whitelist(item.chat_title, self.whitelist):
                continue
            h = self._local_hash(item)
            if h in self._seen_hashes:
                continue
            self._seen_hashes.add(h)
            if len(self._seen_hashes) > 1000:
                self._seen_hashes.clear()
                self._seen_hashes.add(h)

            payload = {
                "source": "zalo_pc",
                "chatTitle": item.chat_title,
                "senderName": item.sender_name or item.chat_title,
                "content": item.content,
            }
            headers = {
                "Authorization": f"Bearer {self.ingest_token}",
                "Content-Type": "application/json",
            }
            try:
                if client is not None:
                    res = await client.post(f"{self.cloud_url}/api/zalo/ingest", json=payload, headers=headers)
                else:
                    async with httpx.AsyncClient(timeout=15.0) as tmp:
                        res = await tmp.post(f"{self.cloud_url}/api/zalo/ingest", json=payload, headers=headers)
                if res.status_code == 200:
                    forwarded += 1
            except Exception as exc:
                logger.warning("ZaloPcListener forward error: %s", exc)
        return forwarded
