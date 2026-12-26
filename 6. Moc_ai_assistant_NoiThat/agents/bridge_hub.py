"""Live Bridge Hub (MỘC v6.5 — GĐ A): Cầu nối cục bộ giữa Antigravity / MỘC Agent và SketchUp 2023.

Thiết kế:
- Nhúng thẳng vào FastAPI `:8000` (không cài OpenClaw), 100% thread-safe in-memory queue.
- Phòng thủ 2 lớp cho mã Ruby: kiểm tra tĩnh ngay tại Backend trước khi xếp hàng đợi,
  và kiểm tra lại trong `ruby_sandbox.rb` bên SketchUp.
- Hỗ trợ đẩy lệnh bất đồng bộ (`wait_timeout_s=0`) hoặc chờ đồng bộ (`wait_timeout_s > 0`)
  nhờ `threading.Event` được đánh thức tức thì khi SketchUp POST kết quả.
- REST API mở sạch (`/v6/bridge/*`), sẵn sàng nối tiếp với LAN Cloud ở các giai đoạn sau.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

BridgeAction = Literal[
    "ping",
    "get_selection_context",
    "get_scene_summary",
    "exec_ruby",
    "capture_viewport",
    "undo_last",
]
BridgeSource = Literal["antigravity", "moc_agent", "lan_cloud", "api"]
BridgeCommandStatus = Literal["pending", "running", "completed", "failed", "timeout"]

DEFAULT_SESSION_ID = "default"
SESSION_ALIVE_TTL_SECONDS = 12.0
MAX_HISTORY_ITEMS = 100

# Các pattern Ruby nguy hiểm bị cấm tuyệt đối (Lớp phòng thủ 1 — đồng bộ với ruby_sandbox.rb)
FORBIDDEN_RUBY_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"(?<![A-Za-z0-9_:])system\s*(?:\(|\s+['\"%])", "Cam goi lenh he thong `system`"),
    (r"`[^`]+`", "Cam thuc thi shell bang backticks"),
    (r"%x[\(\[\{<\|/!]", "Cam thuc thi shell bang `%x`"),
    (r"(?<![A-Za-z0-9_:.])exec\s*(?:\(|\s+['\"])", "Cam goi `exec`"),
    (r"(?<![A-Za-z0-9_:.])spawn\s*(?:\(|\s+['\"])", "Cam goi `spawn`"),
    (r"\bIO\.popen\b", "Cam goi `IO.popen`"),
    (r"\bOpen3\b", "Cam su dung `Open3`"),
    (r"\bKernel\.(?:system|exec|spawn|eval|open)\b", "Cam goi ham nguy hiem tren `Kernel`"),
    (r"\bFile\.(?:delete|unlink|rename|chmod|chown|truncate|write|binwrite)\b", "Cam xoa/ghi file truc tiep qua `File`"),
    (r"\bFileUtils\.(?:rm|rm_r|rm_rf|rmdir|mv|cp)\b", "Cam thao tac file/thu muc qua `FileUtils`"),
    (r"\bDir\.(?:rmdir|delete|unlink)\b", "Cam xoa thu muc qua `Dir`"),
    (r"\b(?:Net::HTTP|TCPSocket|UDPSocket|Socket|OpenURI)\b", "Cam mo ket noi mang truc tiep trong Sandbox"),
    (r"\bUI\.openURL\b", "Cam goi `UI.openURL` trong Sandbox"),
    (r"\b(?:active_model|model)\.(?:save|close|export)\b", "Cam tu dong luu/dong/xuat file model"),
    (r"\bentities\.clear!(?![A-Za-z0-9_])", "Cam xoa trang toan bo scene bang `entities.clear!`"),
    (r"(?<![A-Za-z0-9_:.])(?:exit!(?![A-Za-z0-9_])|exit\b|abort\b)", "Cam thoat tien trinh SketchUp bang `exit`/`abort`"),
    (r"\b(?:WIN32OLE|Fiddle|DL)\b", "Cam goi thu vien native/COM trong Sandbox"),
)

_COMPILED_FORBIDDEN: Tuple[Tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), reason) for pattern, reason in FORBIDDEN_RUBY_PATTERNS
)


def _strip_ruby_line_comments(code: str) -> str:
    """Bỏ phần comment `# ...` đơn giản trên từng dòng để tránh báo nhầm trong chú thích."""
    cleaned_lines: List[str] = []
    for line in code.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("#"):
            cleaned_lines.append("")
        else:
            cleaned_lines.append(line)
    return "\n".join(cleaned_lines)


def validate_ruby_code_safety(code: str) -> List[str]:
    """Kiểm tra tĩnh mã Ruby trước khi gửi sang SketchUp Sandbox. Trả về danh sách lỗi (rỗng = an toàn)."""
    if not isinstance(code, str) or not code.strip():
        return ["Ma Ruby rong."]

    sanitized = _strip_ruby_line_comments(code)
    violations: List[str] = []
    for regex, reason in _COMPILED_FORBIDDEN:
        if regex.search(sanitized):
            violations.append(reason)
    return violations


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------

class BridgeHeartbeatRequest(BaseModel):
    session_id: str = Field(default=DEFAULT_SESSION_ID, min_length=1, max_length=64)
    sketchup_version: str = Field(default="")
    plugin_version: str = Field(default="6.5.0-alpha")
    model_title: str = Field(default="")
    model_path: str = Field(default="")
    units: str = Field(default="mm")
    selection_summary: Optional[Dict[str, Any]] = None
    max_commands: int = Field(default=5, ge=1, le=20)


class BridgeEnqueueRequest(BaseModel):
    action: BridgeAction
    params: Dict[str, Any] = Field(default_factory=dict)
    session_id: Optional[str] = Field(default=None, description="Bỏ trống sẽ tự chọn phiên SketchUp đang hoạt động")
    source: BridgeSource = Field(default="antigravity")
    wait_timeout_s: float = Field(default=0.0, ge=0.0, le=60.0)


class BridgeResultRequest(BaseModel):
    ok: bool
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    traceback: Optional[List[str]] = None
    viewport_base64: Optional[str] = None


class BridgeValidateRubyRequest(BaseModel):
    code: str


# ---------------------------------------------------------------------------
# Internal State Containers
# ---------------------------------------------------------------------------

class _SessionRecord:
    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.sketchup_version = ""
        self.plugin_version = ""
        self.model_title = ""
        self.model_path = ""
        self.units = "mm"
        self.selection_summary: Optional[Dict[str, Any]] = None
        self.last_heartbeat_epoch = 0.0
        self.last_heartbeat_iso = ""

    def is_connected(self, now_epoch: Optional[float] = None) -> bool:
        now = time.monotonic() if now_epoch is None else now_epoch
        return self.last_heartbeat_epoch > 0.0 and (now - self.last_heartbeat_epoch) <= SESSION_ALIVE_TTL_SECONDS

    def to_dict(self, now_epoch: Optional[float] = None) -> Dict[str, Any]:
        now = time.monotonic() if now_epoch is None else now_epoch
        age_s = round(max(0.0, now - self.last_heartbeat_epoch), 2) if self.last_heartbeat_epoch > 0.0 else None
        return {
            "session_id": self.session_id,
            "connected": self.is_connected(now),
            "age_seconds": age_s,
            "sketchup_version": self.sketchup_version,
            "plugin_version": self.plugin_version,
            "model_title": self.model_title,
            "model_path": self.model_path,
            "units": self.units,
            "selection_summary": self.selection_summary,
            "last_heartbeat_at": self.last_heartbeat_iso,
        }


class _CommandRecord:
    def __init__(
        self,
        command_id: str,
        session_id: str,
        action: BridgeAction,
        params: Dict[str, Any],
        source: BridgeSource,
    ) -> None:
        self.command_id = command_id
        self.session_id = session_id
        self.action = action
        self.params = params
        self.source = source
        self.status: BridgeCommandStatus = "pending"
        self.created_at = _utc_now_iso()
        self.started_at: Optional[str] = None
        self.completed_at: Optional[str] = None
        self.ok: Optional[bool] = None
        self.result: Optional[Dict[str, Any]] = None
        self.error: Optional[str] = None
        self.traceback: Optional[List[str]] = None
        self.viewport_base64: Optional[str] = None
        self.done_event = threading.Event()

    def to_dispatch_dict(self) -> Dict[str, Any]:
        return {
            "command_id": self.command_id,
            "action": self.action,
            "params": self.params,
            "source": self.source,
            "created_at": self.created_at,
        }

    def to_dict(self, include_viewport: bool = True) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "command_id": self.command_id,
            "session_id": self.session_id,
            "action": self.action,
            "params": self.params,
            "source": self.source,
            "status": self.status,
            "ok": self.ok,
            "result": self.result,
            "error": self.error,
            "traceback": self.traceback,
            "has_viewport": bool(self.viewport_base64),
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }
        if include_viewport:
            data["viewport_base64"] = self.viewport_base64
        return data


class LiveBridgeHub:
    """Bộ điều phối hàng đợi lệnh thread-safe cho Live Bridge."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: Dict[str, _SessionRecord] = {}
        self._commands: Dict[str, _CommandRecord] = {}
        self._pending_by_session: Dict[str, Deque[str]] = {}
        self._history_ids: Deque[str] = deque(maxlen=MAX_HISTORY_ITEMS)

    def reset(self) -> None:
        """Dọn sạch trạng thái (dùng cho unit test)."""
        with self._lock:
            self._sessions.clear()
            self._commands.clear()
            self._pending_by_session.clear()
            self._history_ids.clear()

    def _resolve_target_session(self, requested: Optional[str]) -> str:
        if requested and requested.strip():
            return requested.strip()
        # Ưu tiên phiên SketchUp vừa gửi heartbeat gần nhất
        now = time.monotonic()
        alive = [s for s in self._sessions.values() if s.is_connected(now)]
        if alive:
            alive.sort(key=lambda s: s.last_heartbeat_epoch, reverse=True)
            return alive[0].session_id
        if self._sessions:
            latest = max(self._sessions.values(), key=lambda s: s.last_heartbeat_epoch)
            return latest.session_id
        return DEFAULT_SESSION_ID

    def heartbeat(self, req: BridgeHeartbeatRequest) -> Dict[str, Any]:
        now = time.monotonic()
        dispatched: List[Dict[str, Any]] = []
        with self._lock:
            sess = self._sessions.get(req.session_id)
            if sess is None:
                sess = _SessionRecord(req.session_id)
                self._sessions[req.session_id] = sess

            sess.sketchup_version = req.sketchup_version
            sess.plugin_version = req.plugin_version
            sess.model_title = req.model_title
            sess.model_path = req.model_path
            sess.units = req.units
            if req.selection_summary is not None:
                sess.selection_summary = req.selection_summary
            sess.last_heartbeat_epoch = now
            sess.last_heartbeat_iso = _utc_now_iso()

            queue = self._pending_by_session.setdefault(req.session_id, deque())
            while queue and len(dispatched) < req.max_commands:
                cmd_id = queue.popleft()
                cmd = self._commands.get(cmd_id)
                if cmd is None or cmd.status != "pending":
                    continue
                cmd.status = "running"
                cmd.started_at = _utc_now_iso()
                dispatched.append(cmd.to_dispatch_dict())

        return {
            "ok": True,
            "session_id": req.session_id,
            "server_time": _utc_now_iso(),
            "commands": dispatched,
        }

    def enqueue(self, req: BridgeEnqueueRequest) -> Tuple[_CommandRecord, bool]:
        if req.action == "exec_ruby":
            code = str(req.params.get("code") or "")
            violations = validate_ruby_code_safety(code)
            if violations:
                raise ValueError("SANDBOX_VIOLATION: " + "; ".join(violations))

        cmd_id = f"cmd_{uuid.uuid4().hex[:12]}"
        with self._lock:
            target_session = self._resolve_target_session(req.session_id)
            rec = _CommandRecord(
                command_id=cmd_id,
                session_id=target_session,
                action=req.action,
                params=dict(req.params),
                source=req.source,
            )
            self._commands[cmd_id] = rec
            self._pending_by_session.setdefault(target_session, deque()).append(cmd_id)
            self._history_ids.append(cmd_id)
            self._prune_old_commands_locked()

        timed_out = False
        if req.wait_timeout_s > 0.0:
            finished = rec.done_event.wait(timeout=req.wait_timeout_s)
            if not finished:
                timed_out = True
                with self._lock:
                    if rec.status in ("pending", "running"):
                        rec.status = "timeout"
                        rec.ok = False
                        rec.error = (
                            f"Het thoi gian cho SketchUp phan hoi ({req.wait_timeout_s}s). "
                            "Kiem tra SketchUp da mo va bat Live Bridge chua."
                        )
                        rec.completed_at = _utc_now_iso()
        return rec, timed_out

    def submit_result(self, command_id: str, req: BridgeResultRequest) -> _CommandRecord:
        with self._lock:
            rec = self._commands.get(command_id)
            if rec is None:
                raise KeyError(f"Khong tim thay command_id '{command_id}'.")

            rec.ok = req.ok
            rec.result = req.result
            rec.error = req.error
            rec.traceback = req.traceback
            rec.viewport_base64 = req.viewport_base64
            rec.status = "completed" if req.ok else "failed"
            rec.completed_at = _utc_now_iso()
            rec.done_event.set()
            return rec

    def get_command(self, command_id: str) -> Optional[_CommandRecord]:
        with self._lock:
            return self._commands.get(command_id)

    def get_status(self) -> Dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            sessions = [s.to_dict(now) for s in self._sessions.values()]
            connected_sessions = [s for s in sessions if s["connected"]]
            pending_count = sum(
                1 for c in self._commands.values() if c.status in ("pending", "running")
            )
            return {
                "connected": len(connected_sessions) > 0,
                "active_session_count": len(connected_sessions),
                "sessions": sessions,
                "pending_commands": pending_count,
                "total_recorded_commands": len(self._history_ids),
                "server_time": _utc_now_iso(),
            }

    def get_history(self, limit: int = 20) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(int(limit), MAX_HISTORY_ITEMS))
        with self._lock:
            ids = list(self._history_ids)[-safe_limit:]
            ids.reverse()
            return [
                self._commands[cid].to_dict(include_viewport=False)
                for cid in ids
                if cid in self._commands
            ]

    def _prune_old_commands_locked(self) -> None:
        keep_ids = set(self._history_ids)
        for q in self._pending_by_session.values():
            keep_ids.update(q)
        stale = [cid for cid in self._commands if cid not in keep_ids]
        for cid in stale:
            self._commands.pop(cid, None)


# Singleton hub dùng chung trong FastAPI process
bridge_hub = LiveBridgeHub()

bridge_router = APIRouter(prefix="/v6/bridge", tags=["moc-v6-bridge"])


@bridge_router.get("/status")
def get_bridge_status() -> Dict[str, Any]:
    return bridge_hub.get_status()


@bridge_router.post("/heartbeat")
def post_bridge_heartbeat(req: BridgeHeartbeatRequest) -> Dict[str, Any]:
    return bridge_hub.heartbeat(req)


@bridge_router.post("/validate_ruby")
def post_bridge_validate_ruby(req: BridgeValidateRubyRequest) -> Dict[str, Any]:
    violations = validate_ruby_code_safety(req.code)
    return {
        "safe": len(violations) == 0,
        "violations": violations,
    }


@bridge_router.post("/commands")
def post_bridge_command(req: BridgeEnqueueRequest) -> Dict[str, Any]:
    try:
        rec, _timed_out = bridge_hub.enqueue(req)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return rec.to_dict(include_viewport=True)


@bridge_router.get("/commands/{command_id}")
def get_bridge_command(command_id: str) -> Dict[str, Any]:
    rec = bridge_hub.get_command(command_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Khong tim thay command_id '{command_id}'.")
    return rec.to_dict(include_viewport=True)


@bridge_router.post("/commands/{command_id}/result")
def post_bridge_command_result(command_id: str, req: BridgeResultRequest) -> Dict[str, Any]:
    try:
        rec = bridge_hub.submit_result(command_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return rec.to_dict(include_viewport=False)


@bridge_router.get("/history")
def get_bridge_history(limit: int = 20) -> Dict[str, Any]:
    return {"items": bridge_hub.get_history(limit=limit)}
