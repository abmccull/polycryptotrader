"""Diagnostic: list active 15-minute crypto markets on Polymarket."""

from __future__ import annotations

import asyncio

from polybot.config import load_settings
from polybot.ingestion.gamma_client import GammaClient
from polybot.utils.logging import setup_logging, get_logger

log = get_logger("check_markets")


async def main() -> None:
    setup_logging("INFO")
    settings = load_settings("config/settings.yaml")

    client = GammaClient(base_url=settings.polymarket.gamma_host)

    try:
        for symbol in ["BTC", "ETH"]:
            markets = await client.find_15min_crypto_markets(symbol)
            log.info(
                "markets_found",
                symbol=symbol,
                count=len(markets),
            )
            for m in markets[:5]:
                log.info(
                    "market",
                    question=m.get("question", "")[:80],
                    condition_id=m.get("conditionId", "")[:16],
                    active=m.get("active", False),
                )
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
