"""Structured trade audit trail persistence."""

from __future__ import annotations

from polybot.storage.database import get_session
from polybot.storage.models import Trade, PositionState
from polybot.utils.logging import get_logger

log = get_logger("trade_logger")


async def record_trade(trade: Trade) -> Trade:
    """Persist a trade record and return it with ID."""
    async with await get_session() as session:
        session.add(trade)
        await session.commit()
        await session.refresh(trade)
        log.info(
            "trade_recorded",
            trade_id=trade.id,
            action=trade.action,
            symbol=trade.symbol,
            price=trade.price,
            size=trade.size,
            strategy=trade.strategy_name,
        )
        return trade


async def create_position_state(position: PositionState) -> PositionState:
    """Create a new position state record."""
    async with await get_session() as session:
        session.add(position)
        await session.commit()
        await session.refresh(position)
        log.info(
            "position_created",
            position_id=position.id,
            token_id=position.token_id,
            entry_price=position.entry_price,
            shares=position.shares_remaining,
        )
        return position


async def update_position_state(position: PositionState) -> None:
    """Update an existing position state."""
    async with await get_session() as session:
        await session.merge(position)
        await session.commit()
