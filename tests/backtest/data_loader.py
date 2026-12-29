"""Load tick data from SQLite database for backtesting."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from polybot.utils.logging import get_logger

log = get_logger("backtest.data_loader")


async def load_tick_data(
    db_path: str,
    start_date: str,
    end_date: str,
    symbol: str = "BTC",
) -> list[dict[str, object]]:
    """Load tick data from a SQLite tick store.

    Args:
        db_path: Path to the tick database
        start_date: Start date string (YYYY-MM-DD)
        end_date: End date string (YYYY-MM-DD)
        symbol: Symbol to filter (default BTC)

    Returns:
        List of tick dicts sorted by timestamp.
    """
    start_ms = int(datetime.strptime(start_date, "%Y-%m-%d").timestamp() * 1000)
    end_ms = int(datetime.strptime(end_date, "%Y-%m-%d").timestamp() * 1000)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.execute(
            """
            SELECT symbol, price, volume, timestamp_ms
            FROM tick_data
            WHERE symbol = ? AND timestamp_ms >= ? AND timestamp_ms <= ?
            ORDER BY timestamp_ms
            """,
            (symbol.upper(), start_ms, end_ms),
        )
        ticks = [dict(row) for row in cursor.fetchall()]
        log.info("data_loaded", symbol=symbol, count=len(ticks), start=start_date, end=end_date)
        return ticks
    finally:
        conn.close()
