"""Standalone tick data collector - captures Binance + Polymarket ticks to DB."""

from __future__ import annotations

import asyncio
import sys

from polybot.config import load_settings
from polybot.ingestion.binance_ws import BinanceWSClient
from polybot.ingestion.price_buffer import PriceBuffer
from polybot.storage.database import init_db, close_db
from polybot.storage.tick_store import TickStore
from polybot.utils.logging import setup_logging, get_logger

log = get_logger("collect_ticks")


async def main() -> None:
    setup_logging("INFO")
    settings = load_settings("config/settings.yaml")
    await init_db(settings)

    buffer = PriceBuffer(maxlen=10000)
    tick_store = TickStore()
    pending_ticks: list[tuple[str, str, float, float | None, int]] = []

    def on_tick(symbol: str, price: float, ts_ms: int) -> None:
        pending_ticks.append(("binance", symbol, price, None, ts_ms))

    client = BinanceWSClient(
        symbols=list(settings.binance.symbols),
        buffer=buffer,
        on_tick=on_tick,
    )

    async def flush_loop() -> None:
        while True:
            await asyncio.sleep(10)
            if pending_ticks:
                batch = pending_ticks.copy()
                pending_ticks.clear()
                count = await tick_store.flush(batch)
                log.info("ticks_flushed", count=count)

    log.info("starting_tick_collection", symbols=list(settings.binance.symbols))

    try:
        await asyncio.gather(
            client.run(),
            flush_loop(),
        )
    except KeyboardInterrupt:
        pass
    finally:
        await client.close()
        # Final flush
        if pending_ticks:
            await tick_store.flush(pending_ticks)
        await close_db()
        log.info("collection_stopped")


if __name__ == "__main__":
    asyncio.run(main())
