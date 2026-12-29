"""Polymarket market data WebSocket client."""

import asyncio
import json
import time
from collections.abc import Callable

import websockets
from websockets.asyncio.client import ClientConnection
from websockets.exceptions import WebSocketException

from polybot.utils.logging import get_logger
from polybot.utils.ws import ws_is_open

logger = get_logger(__name__)


class PolymarketMarketWS:
    """WebSocket client for Polymarket market data (order book updates)."""

    WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
    MAX_BACKOFF_SECONDS = 30
    INITIAL_BACKOFF_SECONDS = 1
    PING_INTERVAL = 20
    PING_TIMEOUT = 10

    def __init__(
        self,
        on_book_update: Callable[[str, list[tuple[float, float]], list[tuple[float, float]]], None] | None = None,
    ):
        """
        Initialize Polymarket market WebSocket client.

        Args:
            on_book_update: Optional callback(token_id, bids, asks) for book updates
                           bids/asks are lists of (price, size) tuples
        """
        self.on_book_update = on_book_update
        self._ws: ClientConnection | None = None
        self._running = False
        self._reconnect_delay = self.INITIAL_BACKOFF_SECONDS
        self.last_message_ts: float | None = None
        self._subscribed_tokens: set[str] = set()
        self._receive_count = 0

        logger.info("polymarket_market_ws_initialized")

    async def subscribe(self, token_ids: list[str]) -> None:
        """
        Subscribe to order book updates for token IDs.

        Args:
            token_ids: List of token IDs to subscribe to
        """
        if not ws_is_open(self._ws) or self._ws is None:
            logger.warning("polymarket_market_ws_not_connected_for_subscribe")
            # Store for later subscription when connected
            self._subscribed_tokens.update(token_ids)
            return

        # Subscribe message format
        subscribe_msg = {
            "type": "subscribe",
            "channel": "market",
            "markets": token_ids,
        }

        try:
            await self._ws.send(json.dumps(subscribe_msg))
            self._subscribed_tokens.update(token_ids)
            logger.info("polymarket_market_ws_subscribed", token_ids=token_ids)
        except Exception as e:
            logger.error(
                "polymarket_market_ws_subscribe_error",
                error=str(e),
                token_ids=token_ids,
            )

    async def unsubscribe(self, token_ids: list[str]) -> None:
        """
        Unsubscribe from order book updates.

        Args:
            token_ids: List of token IDs to unsubscribe from
        """
        if not ws_is_open(self._ws) or self._ws is None:
            logger.warning("polymarket_market_ws_not_connected_for_unsubscribe")
            return

        unsubscribe_msg = {
            "type": "unsubscribe",
            "channel": "market",
            "markets": token_ids,
        }

        try:
            await self._ws.send(json.dumps(unsubscribe_msg))
            self._subscribed_tokens.difference_update(token_ids)
            logger.info("polymarket_market_ws_unsubscribed", token_ids=token_ids)
        except Exception as e:
            logger.error(
                "polymarket_market_ws_unsubscribe_error",
                error=str(e),
                token_ids=token_ids,
            )

    async def run(self) -> None:
        """
        Run the WebSocket client with automatic reconnection.

        This method will run indefinitely, reconnecting on disconnection
        with exponential backoff.
        """
        self._running = True
        logger.info("polymarket_market_ws_starting")

        while self._running:
            try:
                logger.info("polymarket_market_ws_connecting", url=self.WS_URL)

                async with websockets.connect(
                    self.WS_URL,
                    ping_interval=self.PING_INTERVAL,
                    ping_timeout=self.PING_TIMEOUT,
                ) as ws:
                    self._ws = ws
                    self._reconnect_delay = self.INITIAL_BACKOFF_SECONDS
                    logger.info("polymarket_market_ws_connected")

                    # Resubscribe to previously subscribed tokens
                    if self._subscribed_tokens:
                        await self.subscribe(list(self._subscribed_tokens))

                    await self._message_loop()

            except WebSocketException as e:
                logger.warning("polymarket_market_ws_disconnected", error=str(e))
            except Exception as e:
                logger.error(
                    "polymarket_market_ws_error",
                    error=str(e),
                    error_type=type(e).__name__,
                    exc_info=True,
                )

            if self._running:
                logger.info(
                    "polymarket_market_ws_reconnecting",
                    delay_seconds=self._reconnect_delay,
                )
                await asyncio.sleep(self._reconnect_delay)
                # Exponential backoff
                self._reconnect_delay = min(
                    self._reconnect_delay * 2,
                    self.MAX_BACKOFF_SECONDS,
                )

        logger.info("polymarket_market_ws_stopped")

    async def _message_loop(self) -> None:
        """Process incoming WebSocket messages."""
        if self._ws is None:
            return
        async for message in self._ws:
            try:
                self.last_message_ts = time.time()
                data = json.loads(message)

                # Handle different message types
                msg_type = data.get("type")

                if msg_type == "book":
                    await self._handle_book_update(data)
                elif msg_type == "error":
                    logger.error("polymarket_market_ws_error_message", data=data)
                elif msg_type == "subscribed":
                    logger.debug("polymarket_market_ws_subscribed_ack", data=data)
                else:
                    logger.debug(
                        "polymarket_market_ws_unknown_message_type",
                        msg_type=msg_type,
                    )

            except json.JSONDecodeError as e:
                logger.error(
                    "polymarket_market_ws_invalid_json",
                    error=str(e),
                    message=message,
                )
            except Exception as e:
                logger.error(
                    "polymarket_market_ws_message_error",
                    error=str(e),
                    error_type=type(e).__name__,
                )

    async def _handle_book_update(self, data: dict[str, object]) -> None:
        """
        Handle order book update message.

        Expected format:
        {
            "type": "book",
            "market": "token_id",
            "bids": [["0.52", "100.5"], ...],
            "asks": [["0.53", "200.0"], ...]
        }
        """
        try:
            token_id_raw = data.get("market")
            if not token_id_raw:
                logger.warning("polymarket_market_ws_book_missing_market", data=data)
                return
            token_id = str(token_id_raw)

            # Parse bids and asks
            raw_bids = data.get("bids", [])
            raw_asks = data.get("asks", [])
            if not isinstance(raw_bids, list):
                raw_bids = []
            if not isinstance(raw_asks, list):
                raw_asks = []

            bids: list[tuple[float, float]] = []
            for bid in raw_bids:
                try:
                    price = float(bid[0])
                    size = float(bid[1])
                    bids.append((price, size))
                except (ValueError, IndexError, TypeError) as e:
                    logger.warning("polymarket_market_ws_invalid_bid", bid=bid, error=str(e))

            asks: list[tuple[float, float]] = []
            for ask in raw_asks:
                try:
                    price = float(ask[0])
                    size = float(ask[1])
                    asks.append((price, size))
                except (ValueError, IndexError, TypeError) as e:
                    logger.warning("polymarket_market_ws_invalid_ask", ask=ask, error=str(e))

            self._receive_count += 1

            # Call callback
            if self.on_book_update:
                try:
                    self.on_book_update(token_id, bids, asks)
                except Exception as e:
                    logger.error(
                        "polymarket_market_ws_callback_error",
                        error=str(e),
                        token_id=token_id,
                    )

            # Periodic logging
            if self._receive_count % 100 == 0:
                logger.debug(
                    "polymarket_market_ws_updates_received",
                    count=self._receive_count,
                    token_id=token_id,
                    bids_count=len(bids),
                    asks_count=len(asks),
                )

        except Exception as e:
            logger.error(
                "polymarket_market_ws_handle_book_error",
                error=str(e),
                data=data,
                exc_info=True,
            )

    async def close(self) -> None:
        """Cleanly disconnect the WebSocket client."""
        logger.info("polymarket_market_ws_closing")
        self._running = False

        if ws_is_open(self._ws) and self._ws is not None:
            await self._ws.close()

        logger.info(
            "polymarket_market_ws_closed",
            total_updates=self._receive_count,
        )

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
        return ws_is_open(self._ws)
