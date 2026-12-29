"""Live CLOB executor for Polymarket order execution."""

from __future__ import annotations

from typing import Any

from py_clob_client.client import ClobClient
from py_clob_client.clob_types import OrderArgs

from polybot.config import Settings
from polybot.execution.order_types import OrderType
from polybot.utils.logging import get_logger

log = get_logger("live_executor")


class LiveExecutor:
    """
    Live executor for Polymarket CLOB orders.

    Uses py-clob-client to interact with the Polymarket CLOB API.
    Supports GTC, GTD, and FOK order types.
    """

    def __init__(self, settings: Settings) -> None:
        """
        Initialize live executor.

        Args:
            settings: Application settings with Polymarket credentials
        """
        self.settings = settings
        self.client: ClobClient | None = None
        log.info("live_executor_initialized")

    def init_client(self) -> None:
        """
        Initialize ClobClient with POLY_PROXY signature type.

        Creates ClobClient with:
        - POLY_PROXY signature type (type 1)
        - Derived API credentials from private key
        - Configured for Polygon (chain_id 137)
        """
        if not self.settings.poly_private_key:
            raise ValueError("POLY_PRIVATE_KEY not set in environment")

        self.client = ClobClient(
            host=self.settings.polymarket.clob_host,
            key=self.settings.poly_private_key,
            chain_id=self.settings.polymarket.chain_id,
            signature_type=1,  # POLY_PROXY
            funder=self.settings.poly_funder_address or None,
        )

        # Derive API credentials if not provided
        if not self.settings.poly_api_key:
            self.client.create_api_key()
            log.info("api_credentials_derived")
        else:
            self.client.set_api_creds(
                self.settings.poly_api_key,
                self.settings.poly_api_secret,
                self.settings.poly_api_passphrase,
            )

        log.info("clob_client_initialized", host=self.settings.polymarket.clob_host)

    async def execute_buy(
        self,
        token_id: str,
        price: float,
        size: float,
        side: str = "BUY",
        order_type: OrderType = OrderType.GTC,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Execute a buy order on the CLOB.

        Args:
            token_id: Token ID to buy
            price: Limit price (0-1)
            size: Number of shares
            side: Order side (default "BUY")
            order_type: Order type (GTC, GTD, FOK)
            **kwargs: Additional parameters (expiration, etc.)

        Returns:
            Order response from CLOB API

        Raises:
            ValueError: If client not initialized
            Exception: If order placement fails
        """
        if self.client is None:
            raise ValueError("Client not initialized. Call init_client() first.")

        order_args = OrderArgs(
            token_id=token_id,
            price=price,
            size=size,
            side=side,
        )

        # Set order type specific parameters
        if order_type == OrderType.FOK:
            order_args.order_type = "FOK"
        elif order_type == OrderType.GTD:
            order_args.order_type = "GTD"
            if "expiration" in kwargs:
                order_args.expiration = kwargs["expiration"]
        else:
            order_args.order_type = "GTC"

        log.info(
            "executing_buy_order",
            token_id=token_id,
            price=price,
            size=size,
            order_type=order_type.value,
        )

        try:
            response = self.client.create_and_post_order(order_args)
            log.info(
                "buy_order_placed",
                token_id=token_id,
                order_id=response.get("orderID"),
                status=response.get("status"),
            )
            return dict(response)
        except Exception as e:
            log.error(
                "buy_order_failed",
                token_id=token_id,
                error=str(e),
                exc_info=True,
            )
            raise

    async def execute_sell(
        self,
        token_id: str,
        price: float,
        size: float,
        order_type: OrderType = OrderType.GTC,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Execute a sell order on the CLOB.

        Args:
            token_id: Token ID to sell
            price: Limit price (0-1)
            size: Number of shares
            order_type: Order type (GTC, GTD, FOK)
            **kwargs: Additional parameters (expiration, etc.)

        Returns:
            Order response from CLOB API

        Raises:
            ValueError: If client not initialized
            Exception: If order placement fails
        """
        if self.client is None:
            raise ValueError("Client not initialized. Call init_client() first.")

        order_args = OrderArgs(
            token_id=token_id,
            price=price,
            size=size,
            side="SELL",
        )

        # Set order type specific parameters
        if order_type == OrderType.FOK:
            order_args.order_type = "FOK"
        elif order_type == OrderType.GTD:
            order_args.order_type = "GTD"
            if "expiration" in kwargs:
                order_args.expiration = kwargs["expiration"]
        else:
            order_args.order_type = "GTC"

        log.info(
            "executing_sell_order",
            token_id=token_id,
            price=price,
            size=size,
            order_type=order_type.value,
        )

        try:
            response = self.client.create_and_post_order(order_args)
            log.info(
                "sell_order_placed",
                token_id=token_id,
                order_id=response.get("orderID"),
                status=response.get("status"),
            )
            return dict(response)
        except Exception as e:
            log.error(
                "sell_order_failed",
                token_id=token_id,
                error=str(e),
                exc_info=True,
            )
            raise

    def get_order_book(self, token_id: str) -> dict[str, Any] | None:
        """
        Get order book for a token.

        Args:
            token_id: Token ID

        Returns:
            Order book data or None if error
        """
        if self.client is None:
            raise ValueError("Client not initialized. Call init_client() first.")

        try:
            book = self.client.get_order_book(token_id)
            return dict(book) if book is not None else None
        except Exception as e:
            log.error("get_order_book_failed", token_id=token_id, error=str(e))
            return None

    def refresh_prices(
        self, token_id: str
    ) -> tuple[float | None, float | None, float, float]:
        """
        Refresh best bid/ask prices and liquidity depth.

        Args:
            token_id: Token ID

        Returns:
            Tuple of (best_bid, best_ask, bid_depth, ask_depth)
            Returns (None, None, 0.0, 0.0) if book unavailable
        """
        book = self.get_order_book(token_id)
        if not book:
            return (None, None, 0.0, 0.0)

        bids = book.get("bids", [])
        asks = book.get("asks", [])

        best_bid = float(bids[0]["price"]) if bids else None
        best_ask = float(asks[0]["price"]) if asks else None

        # Calculate depth (sum of sizes at top 3 levels)
        bid_depth = sum(float(b["size"]) for b in bids[:3])
        ask_depth = sum(float(a["size"]) for a in asks[:3])

        return (best_bid, best_ask, bid_depth, ask_depth)
