"""Giám sát kết nối WebSocket (60s reconnect timeout + REST 3s fallback)."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional, Sequence


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class WatchdogStatus:
    """Ảnh chụp trạng thái hoạt động của WsWatchdog."""

    mode: str
    last_tick_at: Optional[datetime]
    reconnect_count: int
    last_error: str = ""
    stale_seconds: float = 0.0


class WsWatchdog:
    """Theo dõi luồng giá WebSocket và tự chuyển dự phòng REST khi timeout hoặc lỗi."""

    def __init__(
        self,
        symbols: Sequence[str],
        ws_watch_fn: Callable[[Sequence[str]], Awaitable[dict[str, float]]],
        rest_fetch_fn: Callable[[Sequence[str]], Awaitable[dict[str, float]]],
        on_ticks: Callable[[dict[str, float]], Awaitable[None]],
        *,
        stale_timeout_s: float = 60.0,
        rest_poll_interval_s: float = 3.0,
    ) -> None:
        self.symbols: list[str] = list(symbols)
        self.ws_watch_fn = ws_watch_fn
        self.rest_fetch_fn = rest_fetch_fn
        self.on_ticks = on_ticks
        self.stale_timeout_s = float(stale_timeout_s)
        self.rest_poll_interval_s = float(rest_poll_interval_s)

        self.mode: str = "WS"
        self.reconnect_count: int = 0
        self.last_tick_at: Optional[datetime] = None
        self.last_error: str = ""
        self._running: bool = False

    async def step_once(self, now: Optional[datetime] = None) -> dict[str, float]:
        """Thực hiện 1 nhịp đọc giá từ WS; nếu timeout/lỗi thì fallback sang REST."""
        try:
            ticks = await asyncio.wait_for(
                self.ws_watch_fn(self.symbols),
                timeout=self.stale_timeout_s,
            )
            if ticks:
                self.mode = "WS"
                self.last_tick_at = _ensure_utc(now or _utcnow())
                await self.on_ticks(ticks)
            return ticks
        except (asyncio.TimeoutError, Exception) as exc:
            self.reconnect_count += 1
            self.last_error = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
            self.mode = "REST_FALLBACK"
            ticks = await self.rest_fetch_fn(self.symbols)
            if ticks:
                self.last_tick_at = _ensure_utc(now or _utcnow())
                await self.on_ticks(ticks)
            return ticks

    async def run(self, max_iterations: Optional[int] = None) -> None:
        """Chạy vòng lặp giám sát cho tới khi stop() hoặc đạt max_iterations."""
        self._running = True
        iterations = 0
        while self._running:
            if max_iterations is not None and iterations >= max_iterations:
                break
            await self.step_once()
            iterations += 1
            if not self._running:
                break
            if max_iterations is not None and iterations >= max_iterations:
                break
            if self.mode == "REST_FALLBACK" and self.rest_poll_interval_s > 0:
                await asyncio.sleep(self.rest_poll_interval_s)

    def stop(self) -> None:
        """Dừng vòng lặp giám sát."""
        self._running = False
        self.mode = "STOPPED"

    def status(self, now: Optional[datetime] = None) -> WatchdogStatus:
        """Trả về ảnh chụp trạng thái hiện tại kèm số giây trễ từ tick gần nhất."""
        ts = _ensure_utc(now or _utcnow())
        stale_seconds = (
            max(0.0, (ts - self.last_tick_at).total_seconds())
            if self.last_tick_at is not None
            else 0.0
        )
        return WatchdogStatus(
            mode=self.mode,
            last_tick_at=self.last_tick_at,
            reconnect_count=self.reconnect_count,
            last_error=self.last_error,
            stale_seconds=stale_seconds,
        )
