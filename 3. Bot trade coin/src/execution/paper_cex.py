"""Sàn khớp lệnh ảo PaperCex chuẩn v4.4 (Spot-First, tách 2 ngăn vốn, SINGLE_TP)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.project_manager import (
    ACTIVE_TRADE_STATUSES,
    ProjectState,
    reserve_bucket_funds,
    settle_bucket_funds,
)
from src.database.orm_models import LedgerEvent, Project, SignalRecord, Trade
from src.database.project_repo import get_project, upsert_project_lot

_ALNUM_RE = re.compile(r"[^A-Za-z0-9]")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_project_state(project: Project) -> ProjectState:
    return ProjectState(
        id=project.id,
        name=project.name,
        project_type=project.project_type,
        status=project.status,
        compound_mode=project.compound_mode,
        initial_capital=project.initial_capital,
        spot_usdt_available=project.spot_usdt_available,
        futures_usdt_available=project.futures_usdt_available,
        spot_ratio=project.spot_ratio,
        futures_ratio=project.futures_ratio,
        exchange=project.exchange,
        is_paper=project.is_paper,
    )


def make_client_order_id(
    project_id: str,
    signal_id: Optional[int],
    side: str,
    seq: int = 1,
) -> str:
    """Tạo clientOrderId chỉ gồm ký tự chữ+số ASCII và dài tối đa 20 ký tự."""
    clean_proj = _ALNUM_RE.sub("", project_id or "").upper() or "PRJ"
    side_norm = (side or "").strip().lower()
    side_char = "L" if side_norm == "long" else "S"
    seq_num = max(int(seq), 1)

    if signal_id is not None:
        sig_part = f"S{int(signal_id)}"
    else:
        sig_part = f"S0{uuid4().hex[:4].upper()}"

    tail = f"{sig_part}{side_char}{seq_num}"
    if len(tail) >= 20:
        return tail[-20:]

    max_prefix = 20 - len(tail)
    return f"{clean_proj[:max_prefix]}{tail}"


class PaperCex:
    """Mô phỏng sàn CEX cho Paper Trading, cách ly 2 ngăn Spot/Futures theo dự án."""

    async def open_order(
        self,
        session: AsyncSession,
        project_id: str,
        symbol: str,
        side: str,
        entry_price: float,
        sl_price: float,
        tp2_price: float,
        qty: float,
        *,
        signal_id: Optional[int] = None,
        tp1_price: Optional[float] = None,
        tp_mode: str = "SINGLE_TP",
        leverage: int = 1,
        risk_usdt: float = 0.0,
        fee_rate_in: float = 0.001,
        market_type: Optional[str] = None,
        now: Optional[datetime] = None,
    ) -> Trade:
        """Mở lệnh ảo theo nguyên tắc Spot-First, khóa 1 vị thế/cặp và tách ngăn vốn."""
        side_norm = side.strip().lower()
        if side_norm not in ("long", "short"):
            raise ValueError(f"Invalid side: {side!r}. Expected 'long' or 'short'.")
        if entry_price <= 0.0:
            raise ValueError("entry_price must be strictly positive.")
        if qty <= 0.0:
            raise ValueError("qty must be strictly positive.")
        if leverage < 1:
            raise ValueError("leverage must be >= 1.")
        if fee_rate_in < 0.0:
            raise ValueError("fee_rate_in must be >= 0.")

        symbol_norm = symbol.strip().upper()
        if not symbol_norm:
            raise ValueError("symbol must be a non-empty string.")

        resolved_market = (
            market_type.strip().upper()
            if market_type
            else ("SPOT" if side_norm == "long" else "FUTURES")
        )
        if resolved_market not in ("SPOT", "FUTURES"):
            raise ValueError(
                f"Invalid market_type: {resolved_market!r}. Expected 'SPOT' or 'FUTURES'."
            )
        eff_leverage = 1 if resolved_market == "SPOT" else int(leverage)

        project = await get_project(session, project_id)
        if project is None:
            raise ValueError(f"Project not found: {project_id!r}")
        if project.status != "ACTIVE":
            raise ValueError(
                f"Project {project_id!r} is not ACTIVE (status={project.status!r})."
            )

        active_count_stmt = (
            select(func.count(Trade.id))
            .where(Trade.project_id == project.id)
            .where(Trade.symbol == symbol_norm)
            .where(Trade.status.in_(ACTIVE_TRADE_STATUSES))
        )
        active_count = int((await session.execute(active_count_stmt)).scalar_one() or 0)
        if active_count > 0:
            raise ValueError(
                f"Active position already exists for project {project.id!r} on {symbol_norm!r}."
            )

        notional = float(entry_price) * float(qty)
        required_margin = (
            notional if resolved_market == "SPOT" else (notional / eff_leverage)
        )

        next_state = reserve_bucket_funds(
            state=_to_project_state(project),
            bucket=resolved_market,
            amount_usdt=required_margin,
        )
        project.spot_usdt_available = next_state.spot_usdt_available
        project.futures_usdt_available = next_state.futures_usdt_available

        fee_in = notional * float(fee_rate_in)

        seq = 1
        if signal_id is not None:
            sig_trade_count_stmt = (
                select(func.count(Trade.id))
                .where(Trade.project_id == project.id)
                .where(Trade.signal_id == signal_id)
            )
            seq = int((await session.execute(sig_trade_count_stmt)).scalar_one() or 0) + 1

        client_order_id = make_client_order_id(
            project_id=project.id,
            signal_id=signal_id,
            side=side_norm,
            seq=seq,
        )

        trade = Trade(
            project_id=project.id,
            signal_id=signal_id,
            symbol=symbol_norm,
            side=side_norm,
            market_type=resolved_market,
            status="OPEN",
            client_order_id=client_order_id,
            entry_price=float(entry_price),
            sl_price=float(sl_price),
            tp1_price=float(tp1_price) if tp1_price is not None else None,
            tp2_price=float(tp2_price),
            target_qty=float(qty),
            filled_qty=float(qty),
            protected_qty=float(qty),
            leverage=eff_leverage,
            tp_mode=tp_mode.strip().upper(),
            risk_usdt=float(risk_usdt),
            fees_usdt=fee_in,
            funding_usdt=0.0,
            opened_at=now or _utcnow(),
        )
        session.add(trade)

        if resolved_market == "SPOT" and side_norm == "long":
            base_asset = symbol_norm.split("/")[0]
            await upsert_project_lot(
                session=session,
                project_id=project.id,
                asset=base_asset,
                side="buy",
                fill_qty=float(qty),
                fill_price=float(entry_price),
            )

        if signal_id is not None:
            signal_rec = await session.get(SignalRecord, signal_id)
            if signal_rec is not None:
                signal_rec.status = "EXECUTED"

        await session.flush()
        return trade

    async def close_trade(
        self,
        session: AsyncSession,
        trade_id: int,
        exit_price: float,
        *,
        exit_reason: str = "MANUAL",
        fee_rate_out: float = 0.001,
        funding_usdt: float = 0.0,
        now: Optional[datetime] = None,
    ) -> Trade:
        """Đóng lệnh ảo, hạch toán phí/funding, hoàn gốc + PnL vào đúng ngăn và ghi sổ cái."""
        if exit_price <= 0.0:
            raise ValueError("exit_price must be strictly positive.")
        if fee_rate_out < 0.0:
            raise ValueError("fee_rate_out must be >= 0.")

        trade = await session.get(Trade, trade_id)
        if trade is None:
            raise ValueError(f"Trade not found: {trade_id!r}")
        if trade.status not in ACTIVE_TRADE_STATUSES:
            raise ValueError(
                f"Trade {trade_id!r} is not active (status={trade.status!r})."
            )

        project = await get_project(session, trade.project_id)
        if project is None:
            raise ValueError(f"Project not found: {trade.project_id!r}")

        exit_px = float(exit_price)
        qty = float(trade.filled_qty)
        notional_in = float(trade.entry_price) * qty
        notional_out = exit_px * qty

        if trade.side == "long":
            gross_pnl = (exit_px - float(trade.entry_price)) * qty
        else:
            gross_pnl = (float(trade.entry_price) - exit_px) * qty

        fee_out = notional_out * float(fee_rate_out)
        total_fees = float(trade.fees_usdt) + fee_out
        total_funding = float(trade.funding_usdt) + float(funding_usdt)
        net_pnl_usdt = gross_pnl - total_fees - total_funding
        net_pnl_r = (net_pnl_usdt / float(trade.risk_usdt)) if trade.risk_usdt > 0.0 else 0.0

        released_principal = (
            notional_in
            if trade.market_type == "SPOT"
            else (notional_in / max(int(trade.leverage), 1))
        )

        next_state = settle_bucket_funds(
            state=_to_project_state(project),
            bucket=trade.market_type,
            released_principal=released_principal,
            realized_pnl=gross_pnl,
            fees_usdt=total_fees,
            funding_usdt=total_funding,
        )
        project.spot_usdt_available = next_state.spot_usdt_available
        project.futures_usdt_available = next_state.futures_usdt_available

        if trade.market_type == "SPOT" and trade.side == "long":
            base_asset = trade.symbol.split("/")[0]
            await upsert_project_lot(
                session=session,
                project_id=project.id,
                asset=base_asset,
                side="sell",
                fill_qty=qty,
                fill_price=exit_px,
            )

        session.add(
            LedgerEvent(
                project_id=project.id,
                trade_id=trade.id,
                event_type="TRADE_PNL",
                bucket=trade.market_type,
                amount_usdt=net_pnl_usdt,
                note=f"{trade.symbol} {exit_reason}",
            )
        )
        if funding_usdt != 0.0:
            session.add(
                LedgerEvent(
                    project_id=project.id,
                    trade_id=trade.id,
                    event_type="FUNDING",
                    bucket=trade.market_type,
                    amount_usdt=-float(funding_usdt),
                    note=f"{trade.symbol} FUNDING",
                )
            )

        trade.status = "CLOSED"
        trade.fees_usdt = total_fees
        trade.funding_usdt = total_funding
        trade.net_pnl_usdt = net_pnl_usdt
        trade.net_pnl_r = net_pnl_r
        trade.exit_reason = exit_reason
        trade.closed_at = now or _utcnow()

        await session.flush()
        return trade

    async def process_price_tick(
        self,
        session: AsyncSession,
        project_id: str,
        symbol: str,
        price: float,
        *,
        high: Optional[float] = None,
        low: Optional[float] = None,
        fee_rate_out: float = 0.001,
        slippage_sl: float = 0.001,
        funding_usdt: float = 0.0,
        now: Optional[datetime] = None,
    ) -> list[Trade]:
        """Quét giá/nến để kích hoạt SL hoặc TP cho lệnh OPEN (SINGLE_TP, ưu tiên SL trước TP)."""
        symbol_norm = symbol.strip().upper()
        check_high = float(high) if high is not None else float(price)
        check_low = float(low) if low is not None else float(price)

        stmt = (
            select(Trade)
            .where(Trade.project_id == project_id)
            .where(Trade.symbol == symbol_norm)
            .where(Trade.status == "OPEN")
            .order_by(Trade.id.asc())
        )
        open_trades = list((await session.execute(stmt)).scalars().all())
        closed_trades: list[Trade] = []

        for trade in open_trades:
            if trade.side == "long":
                if check_low <= trade.sl_price:
                    exit_px = float(trade.sl_price) * (1.0 - float(slippage_sl))
                    closed = await self.close_trade(
                        session=session,
                        trade_id=trade.id,
                        exit_price=exit_px,
                        exit_reason="SL",
                        fee_rate_out=fee_rate_out,
                        funding_usdt=funding_usdt,
                        now=now,
                    )
                    closed_trades.append(closed)
                elif check_high >= trade.tp2_price:
                    closed = await self.close_trade(
                        session=session,
                        trade_id=trade.id,
                        exit_price=float(trade.tp2_price),
                        exit_reason="TP",
                        fee_rate_out=fee_rate_out,
                        funding_usdt=funding_usdt,
                        now=now,
                    )
                    closed_trades.append(closed)
            else:
                if check_high >= trade.sl_price:
                    exit_px = float(trade.sl_price) * (1.0 + float(slippage_sl))
                    closed = await self.close_trade(
                        session=session,
                        trade_id=trade.id,
                        exit_price=exit_px,
                        exit_reason="SL",
                        fee_rate_out=fee_rate_out,
                        funding_usdt=funding_usdt,
                        now=now,
                    )
                    closed_trades.append(closed)
                elif check_low <= trade.tp2_price:
                    closed = await self.close_trade(
                        session=session,
                        trade_id=trade.id,
                        exit_price=float(trade.tp2_price),
                        exit_reason="TP",
                        fee_rate_out=fee_rate_out,
                        funding_usdt=funding_usdt,
                        now=now,
                    )
                    closed_trades.append(closed)

        return closed_trades
