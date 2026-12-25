"""Bộ điều phối ExecutionRouter nối ArmedManager + risk_manager + PaperCex + Circuit Breaker."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.project_manager import ACTIVE_TRADE_STATUSES
from src.core.risk_manager import (
    DEFAULT_DAILY_LOSS_LIMIT_PCT,
    DEFAULT_LOSS_STREAK_LIMIT,
    LOSS_STREAK_MIN_R,
    check_project_guards,
    compute_position_size,
)
from src.database.orm_models import Project, Trade
from src.database.project_repo import get_project
from src.execution.armed_manager import ArmedManager
from src.execution.news_guard import NewsGuard, NewsGuardResult
from src.execution.paper_cex import PaperCex


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class RoutingDecision:
    """Kết quả xử lý định tuyến cho một tín hiệu ARMED chạm vùng entry."""

    executed: bool
    signal_id: Optional[int]
    symbol: str
    trade: Optional[Trade] = None
    reason: str = ""
    warning: str = ""


class ExecutionRouter:
    """Điều phối tick giá: đóng SL/TP -> cập nhật Circuit Breaker -> khớp kèo ARMED."""

    def __init__(
        self,
        paper_cex: PaperCex,
        armed_manager: ArmedManager,
        news_guard: Optional[NewsGuard] = None,
        pairs_cfg: Optional[dict] = None,
        *,
        default_futures_leverage: int = 3,
        min_funding_24h_pct: float = -0.09,
    ) -> None:
        self.paper_cex = paper_cex
        self.armed_manager = armed_manager
        self.news_guard = news_guard
        self.default_futures_leverage = int(default_futures_leverage)
        self.min_funding_24h_pct = float(min_funding_24h_pct)

        raw_watchlist = (pairs_cfg or {}).get("watchlist", {}) if isinstance(pairs_cfg, dict) else {}
        self._watchlist: dict[str, dict] = {
            str(sym).strip().upper(): cfg
            for sym, cfg in raw_watchlist.items()
            if isinstance(cfg, dict)
        }

    async def check_news_before_db(
        self,
        now: Optional[datetime] = None,
    ) -> NewsGuardResult:
        """Gọi NewsGuard bên ngoài DB session (không giữ transaction qua lời gọi mạng)."""
        if self.news_guard is None:
            return NewsGuardResult(blocked=False)
        return await self.news_guard.check(now)

    async def _list_closed_trades(
        self,
        session: AsyncSession,
        project_id: str,
    ) -> list[Trade]:
        stmt = (
            select(Trade)
            .where(Trade.project_id == project_id)
            .where(Trade.status == "CLOSED")
            .order_by(Trade.closed_at.asc(), Trade.id.asc())
        )
        return list((await session.execute(stmt)).scalars().all())

    async def _list_open_trades(
        self,
        session: AsyncSession,
        project_id: str,
    ) -> list[Trade]:
        stmt = (
            select(Trade)
            .where(Trade.project_id == project_id)
            .where(Trade.status.in_(ACTIVE_TRADE_STATUSES))
            .order_by(Trade.id.asc())
        )
        return list((await session.execute(stmt)).scalars().all())

    async def _update_circuit_breaker_if_needed(
        self,
        session: AsyncSession,
        project: Project,
        now: datetime,
    ) -> bool:
        """Kích hoạt Circuit Breaker 24h nếu 3 lệnh liên tiếp <= -0.3R hoặc lỗ ngày >= 3.0%."""
        ts = _ensure_utc(now)
        closed_trades = await self._list_closed_trades(session, project.id)
        if not closed_trades:
            return False

        streak_triggered = False
        if len(closed_trades) >= DEFAULT_LOSS_STREAK_LIMIT:
            tail = closed_trades[-DEFAULT_LOSS_STREAK_LIMIT:]
            if all(
                t.net_pnl_r is not None and float(t.net_pnl_r) <= LOSS_STREAK_MIN_R
                for t in tail
            ):
                streak_triggered = True

        daily_net_pnl = sum(
            float(t.net_pnl_usdt or 0.0)
            for t in closed_trades
            if t.closed_at is not None and _ensure_utc(t.closed_at).date() == ts.date()
        )
        daily_loss_triggered = (
            project.initial_capital > 0.0
            and daily_net_pnl < 0.0
            and (abs(daily_net_pnl) / float(project.initial_capital)) * 100.0
            >= DEFAULT_DAILY_LOSS_LIMIT_PCT
        )

        if streak_triggered or daily_loss_triggered:
            project.circuit_breaker_until = ts + timedelta(hours=24)
            await session.flush()
            return True

        return False

    async def process_tick(
        self,
        session: AsyncSession,
        project_id: str,
        symbol: str,
        price: float,
        *,
        high: Optional[float] = None,
        low: Optional[float] = None,
        funding_rate_24h_pct: float = 0.0,
        news_result: Optional[NewsGuardResult] = None,
        now: Optional[datetime] = None,
    ) -> tuple[list[Trade], list[RoutingDecision]]:
        """Xử lý 1 tick giá: kiểm SL/TP lệnh mở, cập nhật Circuit Breaker và khớp kèo ARMED."""
        ts = _ensure_utc(now or _utcnow())
        symbol_norm = symbol.strip().upper()

        closed_trades = await self.paper_cex.process_price_tick(
            session=session,
            project_id=project_id,
            symbol=symbol_norm,
            price=price,
            high=high,
            low=low,
            now=ts,
        )
        if closed_trades:
            project = await get_project(session, project_id)
            if project is not None:
                await self._update_circuit_breaker_if_needed(session, project, ts)

        triggered = await self.armed_manager.find_triggered_armed(
            session=session,
            project_id=project_id,
            symbol=symbol_norm,
            current_price=price,
            high=high,
            low=low,
        )

        decisions: list[RoutingDecision] = []
        news_warning = news_result.warning if news_result is not None else ""

        for sig in triggered:
            if news_result is not None and news_result.blocked:
                decisions.append(
                    RoutingDecision(
                        executed=False,
                        signal_id=sig.id,
                        symbol=symbol_norm,
                        reason=news_result.reason or "NEWS_GUARD_BLOCKED",
                        warning=news_warning,
                    )
                )
                continue

            side_norm = sig.side.strip().lower()
            if side_norm == "short" and funding_rate_24h_pct < self.min_funding_24h_pct:
                decisions.append(
                    RoutingDecision(
                        executed=False,
                        signal_id=sig.id,
                        symbol=symbol_norm,
                        reason=(
                            f"funding_rate_below_min:"
                            f"{funding_rate_24h_pct:.4f}%<{self.min_funding_24h_pct:.4f}%"
                        ),
                        warning=news_warning,
                    )
                )
                continue

            project = await get_project(session, project_id)
            if project is None:
                decisions.append(
                    RoutingDecision(
                        executed=False,
                        signal_id=sig.id,
                        symbol=symbol_norm,
                        reason=f"project_not_found:{project_id}",
                        warning=news_warning,
                    )
                )
                continue

            if project.status != "ACTIVE":
                decisions.append(
                    RoutingDecision(
                        executed=False,
                        signal_id=sig.id,
                        symbol=symbol_norm,
                        reason=f"project_not_active:{project.status}",
                        warning=news_warning,
                    )
                )
                continue

            if (
                project.circuit_breaker_until is not None
                and _ensure_utc(project.circuit_breaker_until) > ts
            ):
                decisions.append(
                    RoutingDecision(
                        executed=False,
                        signal_id=sig.id,
                        symbol=symbol_norm,
                        reason="CIRCUIT_BREAKER_ACTIVE",
                        warning=news_warning,
                    )
                )
                continue

            open_trades = await self._list_open_trades(session, project.id)
            closed_all = await self._list_closed_trades(session, project.id)

            reserved_margin = sum(
                (float(t.entry_price) * float(t.filled_qty))
                if t.market_type == "SPOT"
                else (
                    (float(t.entry_price) * float(t.filled_qty))
                    / max(int(t.leverage), 1)
                )
                for t in open_trades
            )
            project_equity = (
                float(project.spot_usdt_available)
                + float(project.futures_usdt_available)
                + reserved_margin
            )
            open_notional = sum(
                float(t.entry_price) * float(t.filled_qty) for t in open_trades
            )
            same_side_risk_usdt = sum(
                float(t.risk_usdt)
                for t in open_trades
                if t.side.strip().lower() == side_norm
            )
            same_side_open_risk_pct = (
                (same_side_risk_usdt / project_equity) * 100.0
                if project_equity > 0.0
                else 0.0
            )
            daily_net_pnl = sum(
                float(t.net_pnl_usdt or 0.0)
                for t in closed_all
                if t.closed_at is not None and _ensure_utc(t.closed_at).date() == ts.date()
            )
            daily_loss_pct = (
                (abs(daily_net_pnl) / float(project.initial_capital)) * 100.0
                if (project.initial_capital > 0.0 and daily_net_pnl < 0.0)
                else 0.0
            )
            recent_closed_r = [
                float(t.net_pnl_r) for t in closed_all if t.net_pnl_r is not None
            ]

            pair_cfg = self._watchlist.get(symbol_norm, {})
            risk_pct = float(pair_cfg.get("risk_pct", 1.0))
            max_alloc_pct = float(pair_cfg.get("max_alloc_pct", 20.0))
            market_type = "SPOT" if side_norm == "long" else "FUTURES"
            target_leverage = 1 if market_type == "SPOT" else self.default_futures_leverage

            sizing = compute_position_size(
                entry=float(sig.entry),
                sl=float(sig.sl),
                side=side_norm,
                market_type=market_type,
                initial_capital=float(project.initial_capital),
                project_equity=project_equity,
                base_risk_pct=risk_pct,
                max_alloc_pct=max_alloc_pct,
                quality_multiplier=float(sig.quality_multiplier),
                compound_mode=project.compound_mode,
                target_leverage=target_leverage,
                spot_usdt_available=float(project.spot_usdt_available),
                futures_usdt_available=float(project.futures_usdt_available),
                requested_tp_mode=sig.tp_mode or "SINGLE_TP",
            )
            if not sizing.approved:
                decisions.append(
                    RoutingDecision(
                        executed=False,
                        signal_id=sig.id,
                        symbol=symbol_norm,
                        reason=sizing.reason,
                        warning=news_warning,
                    )
                )
                continue

            new_risk_usdt = sizing.coin_size * sizing.effective_risk_dist
            new_risk_pct = (
                (new_risk_usdt / project_equity) * 100.0
                if project_equity > 0.0
                else 0.0
            )

            guard = check_project_guards(
                project_equity=project_equity,
                open_notional=open_notional,
                new_notional=sizing.notional,
                same_side_open_risk_pct=same_side_open_risk_pct,
                new_risk_pct=new_risk_pct,
                daily_loss_pct=daily_loss_pct,
                recent_closed_r=recent_closed_r,
            )
            if not guard.allowed:
                decisions.append(
                    RoutingDecision(
                        executed=False,
                        signal_id=sig.id,
                        symbol=symbol_norm,
                        reason=guard.reason,
                        warning=news_warning,
                    )
                )
                continue

            try:
                trade = await self.paper_cex.open_order(
                    session=session,
                    project_id=project.id,
                    symbol=symbol_norm,
                    side=side_norm,
                    entry_price=float(sig.entry),
                    sl_price=float(sig.sl),
                    tp2_price=float(sig.tp2),
                    qty=sizing.coin_size,
                    signal_id=sig.id,
                    tp1_price=float(sig.tp1) if sig.tp1 is not None else None,
                    tp_mode=sizing.tp_mode,
                    leverage=sizing.effective_leverage,
                    risk_usdt=new_risk_usdt,
                    market_type=market_type,
                    now=ts,
                )
            except ValueError as exc:
                decisions.append(
                    RoutingDecision(
                        executed=False,
                        signal_id=sig.id,
                        symbol=symbol_norm,
                        reason=str(exc),
                        warning=news_warning,
                    )
                )
                continue

            decisions.append(
                RoutingDecision(
                    executed=True,
                    signal_id=sig.id,
                    symbol=symbol_norm,
                    trade=trade,
                    reason="OK",
                    warning=news_warning,
                )
            )

        return closed_trades, decisions
