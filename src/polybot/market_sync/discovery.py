"""Market discovery via Gamma API."""

import asyncio
import time
from typing import Any

from polybot.ingestion.gamma_client import GammaClient
from polybot.market_sync.index_parser import parse_direction, parse_strike, parse_symbol
from polybot.market_sync.market_registry import ActiveMarket, MarketRegistry, MarketState
from polybot.market_sync.slug_generator import is_window_active
from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class MarketDiscovery:
    """Discovers and tracks active 15-minute crypto markets."""

    def __init__(
        self,
        gamma_client: GammaClient,
        registry: MarketRegistry,
        symbols: list[str] | None = None,
    ):
        """
        Initialize market discovery.

        Args:
            gamma_client: GammaClient instance for API access
            registry: MarketRegistry to register discovered markets
            symbols: List of symbols to track (default: ["BTC", "ETH"])
        """
        self.gamma_client = gamma_client
        self.registry = registry
        self.symbols = symbols or ["BTC", "ETH"]
        self._running = False
        self._task: asyncio.Task[None] | None = None
        logger.info("market_discovery_initialized", symbols=self.symbols)

    async def scan(self) -> int:
        """
        Scan for active 15-minute crypto markets.

        Returns:
            Number of new markets discovered
        """
        logger.info("market_discovery_scanning")
        new_markets = 0

        try:
            for symbol in self.symbols:
                # Query Gamma API for 15-minute markets
                markets = await self.gamma_client.find_15min_crypto_markets(symbol)

                for market_data in markets:
                    try:
                        new_market = await self._process_market(symbol, market_data)
                        if new_market:
                            new_markets += 1
                    except Exception as e:
                        logger.error(
                            "market_discovery_process_error",
                            symbol=symbol,
                            error=str(e),
                            exc_info=True,
                        )

            # Retire expired markets
            retired_count = await self._retire_expired_markets()

            logger.info(
                "market_discovery_scan_complete",
                new_markets=new_markets,
                retired_markets=retired_count,
                total_active=self.registry.count,
            )

            return new_markets

        except Exception as e:
            logger.error("market_discovery_scan_failed", error=str(e), exc_info=True)
            return 0

    async def _process_market(
        self, symbol: str, market_data: dict[str, Any]
    ) -> ActiveMarket | None:
        """
        Process a single market from Gamma API.

        Args:
            symbol: Crypto symbol
            market_data: Market data from Gamma API

        Returns:
            ActiveMarket if new market was registered, None otherwise
        """
        try:
            # Extract market fields
            condition_id = market_data.get("condition_id") or market_data.get("id")
            if not condition_id:
                logger.warning("market_missing_condition_id", market_data=market_data)
                return None

            question = market_data.get("question", "")

            # Parse market metadata
            parsed_symbol = parse_symbol(question) or symbol
            strike = parse_strike(question)
            direction = parse_direction(question) or "above"

            if strike is None:
                logger.warning(
                    "market_missing_strike",
                    condition_id=condition_id,
                    question=question,
                )
                return None

            # Extract tokens
            tokens = market_data.get("tokens", [])
            if len(tokens) < 2:
                logger.warning(
                    "market_insufficient_tokens",
                    condition_id=condition_id,
                    tokens=len(tokens),
                )
                return None

            # Assuming first token is YES, second is NO
            token_id_yes = tokens[0].get("token_id")
            token_id_no = tokens[1].get("token_id")

            if not token_id_yes or not token_id_no:
                logger.warning(
                    "market_missing_token_ids",
                    condition_id=condition_id,
                )
                return None

            # Try to extract window_start from market data
            # This might be in different fields depending on Gamma API structure
            window_start = None

            # Try end_date_iso or expiry fields
            end_date_iso = market_data.get("end_date_iso")
            if end_date_iso:
                try:
                    from datetime import datetime
                    dt = datetime.fromisoformat(end_date_iso.replace("Z", "+00:00"))
                    # Window starts 15 minutes before expiry
                    window_start = int(dt.timestamp()) - 900
                except Exception as e:
                    logger.debug("failed_to_parse_end_date", error=str(e))

            # If still no window_start, use current time aligned to 15-min window
            if window_start is None:
                from polybot.market_sync.slug_generator import window_start_for_time
                window_start = window_start_for_time(time.time())

            # Check if window is still active
            if not is_window_active(window_start, buffer_seconds=60):
                logger.debug(
                    "market_window_expired",
                    condition_id=condition_id,
                    window_start=window_start,
                )
                return None

            # Check if already registered
            existing = self.registry.get_by_event_id(condition_id)
            if existing:
                logger.debug("market_already_registered", condition_id=condition_id)
                return None

            # Create and register new market
            market = ActiveMarket(
                symbol=parsed_symbol,
                strike=strike,
                window_start=window_start,
                event_id=condition_id,
                condition_id=condition_id,
                token_id_yes=token_id_yes,
                token_id_no=token_id_no,
                state=MarketState.ACTIVE,
                question=question,
                direction=direction,
            )

            self.registry.register(market)

            logger.info(
                "market_discovered",
                event_id=condition_id,
                symbol=parsed_symbol,
                strike=strike,
                direction=direction,
                window_start=window_start,
            )

            return market

        except Exception as e:
            logger.error(
                "market_process_error",
                error=str(e),
                market_data=market_data,
                exc_info=True,
            )
            return None

    async def _retire_expired_markets(self) -> int:
        """
        Retire markets with expired windows.

        Returns:
            Number of markets retired
        """
        retired_count = 0
        active_markets = self.registry.get_active()

        for market in active_markets:
            # Check if window has expired (with 60s buffer)
            if not is_window_active(market.window_start, buffer_seconds=60):
                # Update state to settling
                self.registry.update_state(market.event_id, MarketState.SETTLING)

                logger.info(
                    "market_window_expired",
                    event_id=market.event_id,
                    symbol=market.symbol,
                    window_start=market.window_start,
                )
                retired_count += 1

        return retired_count

    async def start(self, interval_seconds: int = 60) -> None:
        """
        Start periodic market discovery.

        Args:
            interval_seconds: Seconds between scans
        """
        if self._running:
            logger.warning("market_discovery_already_running")
            return

        self._running = True
        self._task = asyncio.create_task(self._run_loop(interval_seconds))
        logger.info("market_discovery_started", interval_seconds=interval_seconds)

    async def _run_loop(self, interval_seconds: int) -> None:
        """
        Run periodic discovery loop.

        Args:
            interval_seconds: Seconds between scans
        """
        while self._running:
            try:
                await self.scan()
            except Exception as e:
                logger.error(
                    "market_discovery_loop_error",
                    error=str(e),
                    exc_info=True,
                )

            # Wait for next interval
            await asyncio.sleep(interval_seconds)

    async def stop(self) -> None:
        """Stop periodic market discovery."""
        if not self._running:
            return

        logger.info("market_discovery_stopping")
        self._running = False

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

        logger.info("market_discovery_stopped")
