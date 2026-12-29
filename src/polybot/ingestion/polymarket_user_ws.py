"""Polymarket user data WebSocket client."""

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


class PolymarketUserWS:
    """WebSocket client for Polymarket user data (authenticated channel)."""

    WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/user"
    MAX_BACKOFF_SECONDS = 30
    INITIAL_BACKOFF_SECONDS = 1
    PING_INTERVAL = 20
    PING_TIMEOUT = 10

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        api_passphrase: str,
        on_fill: Callable[[str, str, float | None, float | None], None] | None = None,
    ):
        """
        Initialize Polymarket user WebSocket client.

        Args:
            api_key: Polymarket API key
            api_secret: Polymarket API secret
            api_passphrase: Polymarket API passphrase
            on_fill: Optional callback(order_id, status, fill_price, fill_size) for fills
        """
        self.api_key = api_key
        self.api_secret = api_secret
        self.api_passphrase = api_passphrase
        self.on_fill = on_fill
        self._ws: ClientConnection | None = None
        self._running = False
        self._reconnect_delay = self.INITIAL_BACKOFF_SECONDS
        self.last_message_ts: float | None = None
        self._receive_count = 0

        logger.info("polymarket_user_ws_initialized")

    def _build_auth_headers(self) -> dict[str, str]:
        """
        Build authentication headers for WebSocket connection.

        Returns:
            Dictionary of auth headers
        """
        import base64
        import hashlib
        import hmac

        timestamp = str(int(time.time() * 1000))

        # Create signature
        # Format: timestamp + method + path
        message = f"{timestamp}GET/ws/user"
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        signature_b64 = base64.b64encode(signature).decode("utf-8")

        return {
            "POLY-API-KEY": self.api_key,
            "POLY-SIGNATURE": signature_b64,
            "POLY-TIMESTAMP": timestamp,
            "POLY-PASSPHRASE": self.api_passphrase,
        }

    async def run(self) -> None:
        """
        Run the WebSocket client with automatic reconnection.

        This method will run indefinitely, reconnecting on disconnection
        with exponential backoff.
        """
        self._running = True
        logger.info("polymarket_user_ws_starting")

        while self._running:
            try:
                # Build auth headers
                headers = self._build_auth_headers()
                logger.info("polymarket_user_ws_connecting", url=self.WS_URL)

                async with websockets.connect(
                    self.WS_URL,
                    additional_headers=headers,
                    ping_interval=self.PING_INTERVAL,
                    ping_timeout=self.PING_TIMEOUT,
                ) as ws:
                    self._ws = ws
                    self._reconnect_delay = self.INITIAL_BACKOFF_SECONDS
                    logger.info("polymarket_user_ws_connected")

                    await self._message_loop()

            except WebSocketException as e:
                logger.warning("polymarket_user_ws_disconnected", error=str(e))
            except Exception as e:
                logger.error(
                    "polymarket_user_ws_error",
                    error=str(e),
                    error_type=type(e).__name__,
                    exc_info=True,
                )

            if self._running:
                logger.info(
                    "polymarket_user_ws_reconnecting",
                    delay_seconds=self._reconnect_delay,
                )
                await asyncio.sleep(self._reconnect_delay)
                # Exponential backoff
                self._reconnect_delay = min(
                    self._reconnect_delay * 2,
                    self.MAX_BACKOFF_SECONDS,
                )

        logger.info("polymarket_user_ws_stopped")

    async def _message_loop(self) -> None:
        """Process incoming WebSocket messages."""
        if self._ws is None:
            return
        async for message in self._ws:
            try:
                self.last_message_ts = time.time()
                data = json.loads(message)

                # Handle different message types
                msg_type = data.get("type") or data.get("event")

                if msg_type == "ORDER_FILLED" or msg_type == "order_filled":
                    await self._handle_order_filled(data)
                elif msg_type == "ORDER_PLACED" or msg_type == "order_placed":
                    logger.debug("polymarket_user_ws_order_placed", data=data)
                elif msg_type == "ORDER_CANCELLED" or msg_type == "order_cancelled":
                    logger.debug("polymarket_user_ws_order_cancelled", data=data)
                elif msg_type == "error":
                    logger.error("polymarket_user_ws_error_message", data=data)
                elif msg_type == "subscribed":
                    logger.info("polymarket_user_ws_subscribed_ack")
                else:
                    logger.debug(
                        "polymarket_user_ws_unknown_message_type",
                        msg_type=msg_type,
                        data=data,
                    )

                self._receive_count += 1

            except json.JSONDecodeError as e:
                logger.error(
                    "polymarket_user_ws_invalid_json",
                    error=str(e),
                    message=message,
                )
            except Exception as e:
                logger.error(
                    "polymarket_user_ws_message_error",
                    error=str(e),
                    error_type=type(e).__name__,
                )

    async def _handle_order_filled(self, data: dict[str, object]) -> None:
        """
        Handle order filled event.

        Expected format:
        {
            "type": "ORDER_FILLED",
            "order_id": "0x123...",
            "status": "FILLED",
            "fill_price": "0.52",
            "fill_size": "100.0",
            ...
        }
        """
        try:
            order_id_raw = data.get("order_id") or data.get("orderId")
            if not order_id_raw:
                logger.warning("polymarket_user_ws_fill_missing_order_id", data=data)
                return
            order_id = str(order_id_raw)

            status = str(data.get("status", "FILLED"))

            # Parse fill price and size
            fill_price = None
            fill_price_raw = data.get("fill_price") or data.get("fillPrice") or data.get("price")
            if fill_price_raw:
                try:
                    fill_price = float(fill_price_raw)  # type: ignore[arg-type]
                except (TypeError, ValueError):
                    logger.warning("polymarket_user_ws_invalid_fill_price", value=fill_price_raw)

            fill_size = None
            fill_size_raw = data.get("fill_size") or data.get("fillSize") or data.get("size")
            if fill_size_raw:
                try:
                    fill_size = float(fill_size_raw)  # type: ignore[arg-type]
                except (TypeError, ValueError):
                    logger.warning("polymarket_user_ws_invalid_fill_size", value=fill_size_raw)

            logger.info(
                "polymarket_user_ws_order_filled",
                order_id=order_id,
                status=status,
                fill_price=fill_price,
                fill_size=fill_size,
            )

            # Call callback
            if self.on_fill:
                try:
                    self.on_fill(order_id, status, fill_price, fill_size)
                except Exception as e:
                    logger.error(
                        "polymarket_user_ws_fill_callback_error",
                        error=str(e),
                        order_id=order_id,
                    )

        except Exception as e:
            logger.error(
                "polymarket_user_ws_handle_fill_error",
                error=str(e),
                data=data,
                exc_info=True,
            )

    async def close(self) -> None:
        """Cleanly disconnect the WebSocket client."""
        logger.info("polymarket_user_ws_closing")
        self._running = False

        if ws_is_open(self._ws) and self._ws is not None:
            await self._ws.close()

        logger.info(
            "polymarket_user_ws_closed",
            total_messages=self._receive_count,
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
