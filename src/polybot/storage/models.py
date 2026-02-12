"""SQLAlchemy ORM models for trade, tick, and position data."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Market context
    symbol = Column(String, nullable=False, index=True)        # e.g. "BTC", "ETH"
    market_slug = Column(String, nullable=False)               # e.g. "btc-above-105000-15m-1739..."
    event_id = Column(String, nullable=False, index=True)
    condition_id = Column(String, nullable=True)
    token_id = Column(String, nullable=False)
    strike = Column(Float, nullable=True)                      # Strike price (e.g. 105000)
    window_start = Column(Integer, nullable=True)              # Unix ts of 15-min window

    # Trade execution
    action = Column(String, nullable=False, default="BUY")     # BUY or SELL
    side = Column(String, nullable=False, default="YES")       # YES or NO
    price = Column(Float, nullable=False)
    size = Column(Float, nullable=False)                       # shares
    cost = Column(Float, nullable=False)                       # USDC
    order_id = Column(String, nullable=True)
    order_status = Column(String, nullable=True)               # PLACED, FILLED, PAPER, FAILED
    order_type = Column(String, nullable=True)                 # GTC, GTD, FOK
    fill_price = Column(Float, nullable=True)

    # Fee tracking
    fee_paid = Column(Float, nullable=True, default=0.0)

    # Signal context
    strategy_name = Column(String, nullable=True)              # threshold, relative_value, etc.
    pi_true = Column(Float, nullable=True)                     # Model probability
    market_price = Column(Float, nullable=True)                # Price at signal time
    ev = Column(Float, nullable=True)                          # Expected value
    sigma = Column(Float, nullable=True)                       # Volatility at signal time
    confidence = Column(Float, nullable=True)

    # Exit management
    exit_reason = Column(String, nullable=True)
    parent_trade_id = Column(Integer, nullable=True)

    # Resolution
    resolved_correct = Column(Boolean, nullable=True)
    pnl = Column(Float, nullable=True)
    resolved_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class PositionState(Base):
    __tablename__ = "position_states"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trade_id = Column(Integer, nullable=False, index=True)     # FK to Trade
    token_id = Column(String, nullable=False, index=True)
    symbol = Column(String, nullable=False)
    side = Column(String, nullable=False)                      # YES or NO
    entry_price = Column(Float, nullable=False)
    shares_remaining = Column(Float, nullable=False)
    cost_basis = Column(Float, nullable=False)
    high_water_mark = Column(Float, nullable=False)
    profit_taken = Column(Boolean, nullable=False, default=False)
    house_money_taken = Column(Boolean, nullable=False, default=False)
    breakeven_stop_active = Column(Boolean, nullable=False, default=False)
    total_realized = Column(Float, nullable=False, default=0.0)
    market_slug = Column(String, nullable=True)
    window_start = Column(Integer, nullable=True)
    is_open = Column(Boolean, nullable=False, default=True, index=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class TickData(Base):
    __tablename__ = "tick_data"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String, nullable=False)                    # "binance" or "polymarket"
    symbol = Column(String, nullable=False, index=True)
    price = Column(Float, nullable=False)
    volume = Column(Float, nullable=True)
    timestamp_ms = Column(Integer, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MarketSnapshot(Base):
    __tablename__ = "market_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String, nullable=False, index=True)
    market_slug = Column(String, nullable=False)
    event_id = Column(String, nullable=False)
    token_id_yes = Column(String, nullable=True)
    token_id_no = Column(String, nullable=True)
    strike = Column(Float, nullable=True)
    window_start = Column(Integer, nullable=True)
    best_bid_yes = Column(Float, nullable=True)
    best_ask_yes = Column(Float, nullable=True)
    best_bid_no = Column(Float, nullable=True)
    best_ask_no = Column(Float, nullable=True)
    spot_price = Column(Float, nullable=True)
    pi_true = Column(Float, nullable=True)
    sigma = Column(Float, nullable=True)
    captured_at = Column(DateTime, nullable=False, default=datetime.utcnow)
