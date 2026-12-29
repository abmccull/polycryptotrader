"""Tick data persistence for backtesting and live analysis."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select

from polybot.storage.database import get_session
from polybot.storage.models import TickData
from polybot.utils.logging import get_logger

log = get_logger("tick_store")


class TickStore:
    """
    Persistent storage for tick data (price/volume snapshots).

    Provides batch insert and time-range query capabilities.
    """

    async def flush(self, ticks: list[tuple[str, str, float, float | None, int]]) -> int:
        """
        Batch insert tick data.

        Args:
            ticks: List of tuples (source, symbol, price, volume, timestamp_ms)

        Returns:
            Number of ticks inserted

        Example:
            await tick_store.flush([
                ("binance", "BTC", 105432.50, 1.234, 1739500000000),
                ("polymarket", "btc-105000-yes", 0.623, None, 1739500001000),
            ])
        """
        if not ticks:
            return 0

        async with await get_session() as session:
            records = [
                TickData(
                    source=source,
                    symbol=symbol,
                    price=price,
                    volume=volume,
                    timestamp_ms=ts_ms,
                    created_at=datetime.now(UTC).replace(tzinfo=None),
                )
                for source, symbol, price, volume, ts_ms in ticks
            ]
            session.add_all(records)
            await session.commit()

            count = len(records)
            log.info("ticks_flushed", count=count)
            return count

    async def get_ticks(
        self,
        symbol: str,
        start_ms: int,
        end_ms: int,
        source: str | None = None,
    ) -> list[TickData]:
        """
        Query tick data for a symbol within a time range.

        Args:
            symbol: Symbol to query (e.g., "BTC", "ETH")
            start_ms: Start timestamp in milliseconds (inclusive)
            end_ms: End timestamp in milliseconds (inclusive)
            source: Optional source filter ("binance" or "polymarket")

        Returns:
            List of TickData objects ordered by timestamp

        Example:
            ticks = await tick_store.get_ticks(
                "BTC",
                start_ms=1739500000000,
                end_ms=1739501000000,
                source="binance"
            )
        """
        async with await get_session() as session:
            stmt = (
                select(TickData)
                .where(
                    TickData.symbol == symbol,
                    TickData.timestamp_ms >= start_ms,
                    TickData.timestamp_ms <= end_ms,
                )
                .order_by(TickData.timestamp_ms)
            )
            if source:
                stmt = stmt.where(TickData.source == source)

            result = await session.execute(stmt)
            ticks = list(result.scalars().all())

            log.debug(
                "ticks_retrieved",
                symbol=symbol,
                start_ms=start_ms,
                end_ms=end_ms,
                source=source,
                count=len(ticks),
            )

            return ticks

    async def get_latest_tick(
        self, symbol: str, source: str | None = None
    ) -> TickData | None:
        """
        Get the most recent tick for a symbol.

        Args:
            symbol: Symbol to query
            source: Optional source filter

        Returns:
            Latest TickData or None if no ticks found
        """
        async with await get_session() as session:
            query = select(TickData).where(TickData.symbol == symbol)

            if source:
                query = query.where(TickData.source == source)

            query = query.order_by(TickData.timestamp_ms.desc()).limit(1)

            result = await session.execute(query)
            tick = result.scalar_one_or_none()

            return tick
