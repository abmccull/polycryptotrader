"""SQLAlchemy ORM models for trade, tick, and position data."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    """Naive UTC timestamp for SQLite DateTime columns."""
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Trade(Base):
    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Market context
    symbol: Mapped[str] = mapped_column(String, nullable=False, index=True)
    market_slug: Mapped[str] = mapped_column(String, nullable=False)
    event_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    condition_id: Mapped[str | None] = mapped_column(String, nullable=True)
    token_id: Mapped[str] = mapped_column(String, nullable=False)
    strike: Mapped[float | None] = mapped_column(Float, nullable=True)
    window_start: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Trade execution
    action: Mapped[str] = mapped_column(String, nullable=False, default="BUY")
    side: Mapped[str] = mapped_column(String, nullable=False, default="YES")
    price: Mapped[float] = mapped_column(Float, nullable=False)
    size: Mapped[float] = mapped_column(Float, nullable=False)
    cost: Mapped[float] = mapped_column(Float, nullable=False)
    order_id: Mapped[str | None] = mapped_column(String, nullable=True)
    order_status: Mapped[str | None] = mapped_column(String, nullable=True)
    order_type: Mapped[str | None] = mapped_column(String, nullable=True)
    fill_price: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Fee tracking
    fee_paid: Mapped[float | None] = mapped_column(Float, nullable=True, default=0.0)

    # Signal context
    strategy_name: Mapped[str | None] = mapped_column(String, nullable=True)
    pi_true: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    ev: Mapped[float | None] = mapped_column(Float, nullable=True)
    sigma: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Exit management
    exit_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    parent_trade_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Resolution
    resolved_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow, onupdate=_utcnow
    )


class PositionState(Base):
    __tablename__ = "position_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    token_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    side: Mapped[str] = mapped_column(String, nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    shares_remaining: Mapped[float] = mapped_column(Float, nullable=False)
    cost_basis: Mapped[float] = mapped_column(Float, nullable=False)
    high_water_mark: Mapped[float] = mapped_column(Float, nullable=False)
    profit_taken: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    house_money_taken: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    breakeven_stop_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    total_realized: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    market_slug: Mapped[str | None] = mapped_column(String, nullable=True)
    window_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow, onupdate=_utcnow
    )


class TickData(Base):
    __tablename__ = "tick_data"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    symbol: Mapped[str] = mapped_column(String, nullable=False, index=True)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    timestamp_ms: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utcnow)


class MarketSnapshot(Base):
    __tablename__ = "market_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String, nullable=False, index=True)
    market_slug: Mapped[str] = mapped_column(String, nullable=False)
    event_id: Mapped[str] = mapped_column(String, nullable=False)
    token_id_yes: Mapped[str | None] = mapped_column(String, nullable=True)
    token_id_no: Mapped[str | None] = mapped_column(String, nullable=True)
    strike: Mapped[float | None] = mapped_column(Float, nullable=True)
    window_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    best_bid_yes: Mapped[float | None] = mapped_column(Float, nullable=True)
    best_ask_yes: Mapped[float | None] = mapped_column(Float, nullable=True)
    best_bid_no: Mapped[float | None] = mapped_column(Float, nullable=True)
    best_ask_no: Mapped[float | None] = mapped_column(Float, nullable=True)
    spot_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    pi_true: Mapped[float | None] = mapped_column(Float, nullable=True)
    sigma: Mapped[float | None] = mapped_column(Float, nullable=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utcnow)
