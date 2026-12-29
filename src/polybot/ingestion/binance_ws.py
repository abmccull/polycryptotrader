"""Binance WebSocket client for real-time price data."""

import asyncio
import json
import time
from collections.abc import Callable

import websockets
from websockets.asyncio.client import ClientConnection
from websockets.exceptions import WebSocketException

from polybot.ingestion.price_buffer import PriceBuffer
from polybot.utils.logging import get_logger
from polybot.utils.ws import ws_is_closed, ws_is_open

logger = get_logger(__name__)


class BinanceWSClient:
    """WebSocket client for Binance real-time trade streams."""

    BASE_URL = "wss://stream.binance.com:9443/stream"
    MAX_BACKOFF_SECONDS = 30
    INITIAL_BACKOFF_SECONDS = 1

    def __init__(
        self,
        symbols: list[str],
        buffer: PriceBuffer | None = None,
        on_tick: Callable[[str, float, int], None] | None = None,
        buffers: dict[str, PriceBuffer] | None = None,
    ):
        """
        Initialize Binance WebSocket client.

        Args:
            symbols: List of trading symbols (e.g., ["btcusdt", "ethusdt"])
            buffer: Optional shared PriceBuffer (legacy single-buffer mode)
            on_tick: Optional callback(symbol, price, timestamp_ms) for each tick
            buffers: Optional per-symbol buffers keyed by canonical symbol (BTC, ETH)
        """
        self.symbols = [s.lower() for s in symbols]
        self.buffer = buffer
        self.buffers = buffers or {}
        self.on_tick = on_tick
        self._ws: ClientConnection | None = None
        self._running = False
        self._reconnect_delay = self.INITIAL_BACKOFF_SECONDS
        self.last_message_ts: float | None = None
        self._receive_count = 0

        logger.info("binance_ws_client_initialized", symbols=self.symbols)

    def _build_stream_url(self) -> str:
        """Build combined stream URL for multiple symbols."""
        # Format: btcusdt@trade/ethusdt@trade
        streams = "/".join([f"{symbol}@trade" for symbol in self.symbols])
        return f"{self.BASE_URL}?streams={streams}"

    async def run(self) -> None:
        """
        Run the WebSocket client with automatic reconnection.

        This method will run indefinitely, reconnecting on disconnection
        with exponential backoff.
        """
        self._running = True
        logger.info("binance_ws_client_starting")

        while self._running:
            try:
                url = self._build_stream_url()
                logger.info("binance_ws_connecting", url=url)

                async with websockets.connect(
                    url,
                    ping_interval=20,
                    ping_timeout=10,
                ) as ws:
                    self._ws = ws
                    self._reconnect_delay = self.INITIAL_BACKOFF_SECONDS
                    logger.info("binance_ws_connected")

                    await self._message_loop()

            except WebSocketException as e:
                logger.warning("binance_ws_disconnected", error=str(e))
            except Exception as e:
                logger.error(
                    "binance_ws_error",
                    error=str(e),
                    error_type=type(e).__name__,
                    exc_info=True,
                )

            if self._running:
                logger.info(
                    "binance_ws_reconnecting",
                    delay_seconds=self._reconnect_delay,
                )
                await asyncio.sleep(self._reconnect_delay)
                # Exponential backoff
                self._reconnect_delay = min(
                    self._reconnect_delay * 2,
                    self.MAX_BACKOFF_SECONDS,
                )

        logger.info("binance_ws_client_stopped")

    async def _message_loop(self) -> None:
        """Process incoming WebSocket messages."""
        if self._ws is None:
            return
        async for message in self._ws:
            try:
                self.last_message_ts = time.time()
                data = json.loads(message)

                # Combined stream format wraps data in {"stream": "...", "data": {...}}
                if "stream" in data and "data" in data:
                    trade_data = data["data"]
                else:
                    trade_data = data

                # Parse trade message
                # Expected format: {"e":"trade","s":"BTCUSDT","p":"42000.50","T":1234567890123}
                if trade_data.get("e") == "trade":
                    symbol = trade_data["s"]
                    price = float(trade_data["p"])
                    timestamp_ms = trade_data["T"]

                    # Push to the matching per-symbol buffer when available
                    canonical = str(symbol).replace("USDT", "").upper()
                    target = self.buffers.get(canonical) or self.buffer
                    if target is not None:
                        target.push(price, timestamp_ms)
                    self._receive_count += 1

                    # Call optional callback
                    if self.on_tick:
                        try:
                            self.on_tick(symbol, price, timestamp_ms)
                        except Exception as e:
                            logger.error(
                                "binance_ws_tick_callback_error",
                                error=str(e),
                                symbol=symbol,
                            )

                    # Periodic logging
                    if self._receive_count % 100 == 0:
                        logger.debug(
                            "binance_ws_ticks_received",
                            count=self._receive_count,
                            symbol=symbol,
                            price=price,
                        )

            except json.JSONDecodeError as e:
                logger.error("binance_ws_invalid_json", error=str(e), message=message)
            except KeyError as e:
                logger.error(
                    "binance_ws_missing_field",
                    error=str(e),
                    message=message,
                )
            except Exception as e:
                logger.error(
                    "binance_ws_message_error",
                    error=str(e),
                    error_type=type(e).__name__,
                )

    async def close(self) -> None:
        """Cleanly disconnect the WebSocket client."""
        logger.info("binance_ws_client_closing")
        self._running = False

        if ws_is_open(self._ws) and self._ws is not None:
            await self._ws.close()

        logger.info("binance_ws_client_closed", total_ticks=self._receive_count)

    def get_latency_ms(self) -> float | None:
        """
        Get time since last message received.

        Returns:
            Latency in milliseconds or None if no messages received
        """
        if self.last_message_ts is None:
            return None
        return (time.time() - self.last_message_ts) * 1000

    @property
    def is_connected(self) -> bool:
        """Check if WebSocket is currently connected."""
        return ws_is_open(self._ws) and not ws_is_closed(self._ws)
