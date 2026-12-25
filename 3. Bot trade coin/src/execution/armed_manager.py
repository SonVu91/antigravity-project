"""Hàng đợi tín hiệu ARMED (tối đa 1 Long + 1 Short/cặp, asyncio.Lock, Auto-Recall)."""
from __future__ import annotations

import asyncio
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.orm_models import SignalRecord
from src.database.project_repo import get_project


class ArmedManager:
    """Quản lý vòng đời kèo ARMED cho từng cặp coin của dự án với khóa asyncio.Lock."""

    def __init__(self) -> None:
        self._locks: dict[tuple[str, str], asyncio.Lock] = {}

    def _get_lock(self, project_id: str, symbol: str) -> asyncio.Lock:
        key = (project_id.strip(), symbol.strip().upper())
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    async def arm_signal(
        self,
        session: AsyncSession,
        project_id: str,
        signal_id: int,
        *,
        replace_existing: bool = False,
    ) -> SignalRecord:
        """Đưa tín hiệu vào hàng đợi ARMED (tối đa 1 Long + 1 Short cho mỗi cặp)."""
        signal = await session.get(SignalRecord, signal_id)
        if signal is None:
            raise ValueError(f"Signal not found: {signal_id!r}")

        async with self._get_lock(project_id, signal.symbol):
            project = await get_project(session, project_id)
            if project is None:
                raise ValueError(f"Project not found: {project_id!r}")
            if project.status != "ACTIVE":
                raise ValueError(
                    f"Project {project_id!r} is not ACTIVE (status={project.status!r})."
                )

            if signal.status not in ("NEW", "ARMED"):
                raise ValueError(
                    f"Signal {signal_id!r} cannot be armed from status {signal.status!r}."
                )

            existing_stmt = (
                select(SignalRecord)
                .where(SignalRecord.project_id == project.id)
                .where(SignalRecord.symbol == signal.symbol)
                .where(SignalRecord.side == signal.side)
                .where(SignalRecord.status == "ARMED")
                .where(SignalRecord.id != signal.id)
            )
            existing_same_side = list((await session.execute(existing_stmt)).scalars().all())

            if existing_same_side:
                if not replace_existing:
                    raise ValueError(
                        f"Project {project.id!r} already has an ARMED {signal.side!r} "
                        f"signal for {signal.symbol!r}."
                    )
                for old_sig in existing_same_side:
                    old_sig.status = "CANCELLED"

            signal.project_id = project.id
            signal.status = "ARMED"
            await session.flush()
            return signal

    async def cancel_armed(
        self,
        session: AsyncSession,
        signal_id: int,
    ) -> SignalRecord:
        """Hủy kèo đang ở trạng thái ARMED sang CANCELLED."""
        signal = await session.get(SignalRecord, signal_id)
        if signal is None:
            raise ValueError(f"Signal not found: {signal_id!r}")

        if signal.project_id:
            async with self._get_lock(signal.project_id, signal.symbol):
                if signal.status != "ARMED":
                    raise ValueError(
                        f"Signal {signal_id!r} is not ARMED (status={signal.status!r})."
                    )
                signal.status = "CANCELLED"
                await session.flush()
                return signal

        if signal.status != "ARMED":
            raise ValueError(
                f"Signal {signal_id!r} is not ARMED (status={signal.status!r})."
            )
        signal.status = "CANCELLED"
        await session.flush()
        return signal

    async def list_armed(
        self,
        session: AsyncSession,
        project_id: Optional[str] = None,
        symbol: Optional[str] = None,
    ) -> list[SignalRecord]:
        """Liệt kê danh sách kèo đang ở trạng thái ARMED."""
        stmt = (
            select(SignalRecord)
            .where(SignalRecord.status == "ARMED")
            .order_by(SignalRecord.id.asc())
        )
        if project_id is not None:
            stmt = stmt.where(SignalRecord.project_id == project_id)
        if symbol is not None:
            stmt = stmt.where(SignalRecord.symbol == symbol.strip().upper())
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def _check_auto_recall_unlocked(
        self,
        session: AsyncSession,
        project_id: str,
        symbol: str,
        current_price: float,
        *,
        high: Optional[float] = None,
        low: Optional[float] = None,
    ) -> list[SignalRecord]:
        symbol_norm = symbol.strip().upper()
        check_high = float(high) if high is not None else float(current_price)
        check_low = float(low) if low is not None else float(current_price)

        stmt = (
            select(SignalRecord)
            .where(SignalRecord.project_id == project_id)
            .where(SignalRecord.symbol == symbol_norm)
            .where(SignalRecord.status == "ARMED")
            .order_by(SignalRecord.id.asc())
        )
        armed_signals = list((await session.execute(stmt)).scalars().all())
        recalled: list[SignalRecord] = []

        for sig in armed_signals:
            side = sig.side.strip().lower()
            if side == "long":
                if check_low <= sig.sl or check_high >= sig.tp2:
                    sig.status = "EXPIRED"
                    recalled.append(sig)
            elif side == "short":
                if check_high >= sig.sl or check_low <= sig.tp2:
                    sig.status = "EXPIRED"
                    recalled.append(sig)

        if recalled:
            await session.flush()
        return recalled

    async def check_auto_recall(
        self,
        session: AsyncSession,
        project_id: str,
        symbol: str,
        current_price: float,
        *,
        high: Optional[float] = None,
        low: Optional[float] = None,
    ) -> list[SignalRecord]:
        """Thu hồi kèo ARMED sang EXPIRED nếu giá vỡ SL hoặc chạy chạm TP2 trước khi khớp."""
        async with self._get_lock(project_id, symbol):
            return await self._check_auto_recall_unlocked(
                session=session,
                project_id=project_id,
                symbol=symbol,
                current_price=current_price,
                high=high,
                low=low,
            )

    async def find_triggered_armed(
        self,
        session: AsyncSession,
        project_id: str,
        symbol: str,
        current_price: float,
        *,
        high: Optional[float] = None,
        low: Optional[float] = None,
    ) -> list[SignalRecord]:
        """Chạy Auto-Recall trước, sau đó lọc các kèo ARMED còn sống đã chạm vùng entry."""
        symbol_norm = symbol.strip().upper()
        check_high = float(high) if high is not None else float(current_price)
        check_low = float(low) if low is not None else float(current_price)

        async with self._get_lock(project_id, symbol_norm):
            await self._check_auto_recall_unlocked(
                session=session,
                project_id=project_id,
                symbol=symbol_norm,
                current_price=current_price,
                high=high,
                low=low,
            )

            stmt = (
                select(SignalRecord)
                .where(SignalRecord.project_id == project_id)
                .where(SignalRecord.symbol == symbol_norm)
                .where(SignalRecord.status == "ARMED")
                .order_by(SignalRecord.id.asc())
            )
            surviving = list((await session.execute(stmt)).scalars().all())
            triggered: list[SignalRecord] = []

            for sig in surviving:
                side = sig.side.strip().lower()
                if side == "long" and check_low <= sig.entry:
                    triggered.append(sig)
                elif side == "short" and check_high >= sig.entry:
                    triggered.append(sig)

            return triggered
