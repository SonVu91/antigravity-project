"""SQLAlchemy 2.0 ORM models chuẩn v4.4 cho tầng cơ sở dữ liệu SQLite Async."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base Declarative cho toàn bộ ORM models."""


class Project(Base):
    """Bảng quản lý quỹ dự án độc lập (tách 2 ngăn Spot & Futures)."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    project_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    compound_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="COMPOUND"
    )
    initial_capital: Mapped[float] = mapped_column(Float, nullable=False)
    spot_usdt_available: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    futures_usdt_available: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    spot_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.75)
    futures_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.25)
    exchange: Mapped[str] = mapped_column(String(32), nullable=False, default="binance")
    is_paper: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    circuit_breaker_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class SignalRecord(Base):
    """Bảng lưu tín hiệu từ SD/Range Engine (project_id=NULL khi SCANNER_ONLY)."""

    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("projects.id"), nullable=True
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    engine: Mapped[str] = mapped_column(String(16), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    mode: Mapped[str] = mapped_column(String(24), nullable=False)
    tp_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    grade: Mapped[str] = mapped_column(String(8), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    entry: Mapped[float] = mapped_column(Float, nullable=False)
    sl: Mapped[float] = mapped_column(Float, nullable=False)
    tp1: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tp2: Mapped[float] = mapped_column(Float, nullable=False)
    net_rr: Mapped[float] = mapped_column(Float, nullable=False)
    blended_rr: Mapped[float] = mapped_column(Float, nullable=False)
    quality_multiplier: Mapped[float] = mapped_column(
        Float, nullable=False, default=1.0
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="NEW")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class Trade(Base):
    """Bảng giao dịch thực thi (theo dõi protected_qty, OCO/OTOCO, clientOrderId)."""

    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("projects.id"), nullable=False
    )
    signal_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("signals.id"), nullable=True
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    market_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    client_order_id: Mapped[Optional[str]] = mapped_column(
        String(20), unique=True, nullable=True
    )
    exchange_order_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    order_list_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    sl_price: Mapped[float] = mapped_column(Float, nullable=False)
    tp1_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tp2_price: Mapped[float] = mapped_column(Float, nullable=False)
    target_qty: Mapped[float] = mapped_column(Float, nullable=False)
    filled_qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    protected_qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    leverage: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    tp_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="SINGLE_TP"
    )
    risk_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fees_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    funding_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    net_pnl_usdt: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    net_pnl_r: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    exit_reason: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    opened_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    closed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class LedgerEvent(Base):
    """Sổ cái ghi nhận mọi biến động vốn, PnL, phí BNB và Funding theo ngăn."""

    __tablename__ = "ledger_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("projects.id"), nullable=False
    )
    trade_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("trades.id"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    bucket: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_usdt: Mapped[float] = mapped_column(Float, nullable=False)
    note: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class ProjectLot(Base):
    """Tồn kho tài sản coin tách lô riêng cho từng dự án."""

    __tablename__ = "project_lots"
    __table_args__ = (
        UniqueConstraint("project_id", "asset", name="uq_project_asset"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("projects.id"), nullable=False
    )
    asset: Mapped[str] = mapped_column(String(16), nullable=False)
    qty: Mapped[float] = mapped_column(Float, nullable=False)
    avg_cost_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
