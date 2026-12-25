"""Bộ lọc tin sốc vĩ mô NewsGuard (macro_calendar.yaml ±60 phút + AI Fail-Open)."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Awaitable, Callable, Optional, Sequence

import yaml

from config.settings import CONFIG_DIR

logger = logging.getLogger(__name__)

DEFAULT_WINDOW_MINUTES = 60


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_event_time(raw: object) -> Optional[datetime]:
    if isinstance(raw, datetime):
        return _ensure_utc(raw)
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return _ensure_utc(datetime.fromisoformat(text))
    return None


@dataclass
class NewsGuardResult:
    """Kết quả kiểm tra tin sốc từ lịch cứng hoặc bộ kiểm AI."""

    blocked: bool
    reason: str = ""
    warning: str = ""
    source: str = "calendar"


class NewsGuard:
    """Chặn giao dịch quanh sự kiện vĩ mô lớn và hỗ trợ AI Fail-Open có cảnh báo."""

    def __init__(
        self,
        calendar_path: Path = CONFIG_DIR / "macro_calendar.yaml",
        window_minutes: Optional[int] = None,
        ai_checker: Optional[Callable[[datetime], Awaitable[tuple[bool, str]]]] = None,
        events: Optional[Sequence[dict]] = None,
    ) -> None:
        self.calendar_path = Path(calendar_path)
        self.ai_checker = ai_checker
        self._init_warning: str = ""
        self._events: list[tuple[str, datetime, str]] = []

        loaded_window = DEFAULT_WINDOW_MINUTES
        raw_events: Sequence[dict] = ()

        if events is not None:
            raw_events = events
        elif self.calendar_path.exists():
            try:
                with open(self.calendar_path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                if isinstance(data, dict):
                    loaded_window = int(data.get("window_minutes", DEFAULT_WINDOW_MINUTES))
                    raw_events = data.get("events", []) or []
            except Exception as exc:
                self._init_warning = f"Failed to load macro calendar {self.calendar_path}: {exc}"
                logger.warning(self._init_warning)
        else:
            self._init_warning = f"Macro calendar file not found: {self.calendar_path}"
            logger.warning(self._init_warning)

        self.window_minutes = (
            int(window_minutes) if window_minutes is not None else int(loaded_window)
        )

        for item in raw_events:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "Macro Event")).strip() or "Macro Event"
            impact = str(item.get("impact", "HIGH")).strip().upper()
            parsed_time = _parse_event_time(item.get("time_utc"))
            if parsed_time is not None:
                self._events.append((name, parsed_time, impact))

    def check_calendar(self, now: Optional[datetime] = None) -> NewsGuardResult:
        """Kiểm tra thời điểm hiện tại có nằm trong vùng cấm ±window_minutes không."""
        ts = _ensure_utc(now or _utcnow())
        window_seconds = self.window_minutes * 60

        for name, event_time, _impact in self._events:
            if abs((ts - event_time).total_seconds()) <= window_seconds:
                return NewsGuardResult(
                    blocked=True,
                    reason=f"Macro event {name} within ±{self.window_minutes}m",
                    source="calendar",
                )

        return NewsGuardResult(
            blocked=False,
            reason="",
            warning=self._init_warning,
            source="calendar",
        )

    async def check(self, now: Optional[datetime] = None) -> NewsGuardResult:
        """Kiểm tra lịch cứng trước; nếu qua thì kiểm tra AI checker (Fail-Open khi lỗi)."""
        ts = _ensure_utc(now or _utcnow())
        cal_result = self.check_calendar(ts)
        if cal_result.blocked:
            return cal_result

        if self.ai_checker is not None:
            try:
                blocked, reason = await self.ai_checker(ts)
                if blocked:
                    return NewsGuardResult(
                        blocked=True,
                        reason=reason or "Blocked by AI news guard",
                        source="ai",
                    )
            except Exception as exc:
                warning_msg = f"AI news guard fail-open: {exc}"
                logger.warning(warning_msg)
                return NewsGuardResult(
                    blocked=False,
                    reason="",
                    warning=warning_msg,
                    source="ai_fail_open",
                )

        return cal_result
