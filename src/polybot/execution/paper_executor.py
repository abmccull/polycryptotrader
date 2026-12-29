"""Paper trading executor for simulating order execution."""

from __future__ import annotations

import uuid
from typing import Any

from polybot.config import Settings
from polybot.execution.order_types import OrderType
from polybot.utils.logging import get_logger

log = get_logger("paper_executor")


class PaperExecutor:
    """
    Paper trading executor that simulates order fills.

    Simulates fills at requested price (optimistic for paper mode).
    Tracks paper positions in memory for quick lookup.
    """

    def __init__(self, settings: Settings) -> None:
        """
        Initialize paper executor.

        Args:
            settings: Application settings
        """
        self.settings = settings
        self.positions: dict[str, dict[str, Any]] = {}  # token_id -> position data
        log.info("paper_executor_initialized")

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
        Simulate a buy order execution.

        Args:
            token_id: Token ID to buy
            price: Limit price
            size: Number of shares
            side: Order side (default "BUY")
            order_type: Order type
            **kwargs: Additional order parameters

        Returns:
            Simulated order response with FILLED status
        """
        order_id = f"PAPER-{uuid.uuid4().hex[:8]}"
        cost = price * size
        fee = price * (1.0 - price) * self.settings.fees.fee_rate * size

        log.info(
            "paper_buy_executed",
            order_id=order_id,
            token_id=token_id,
            price=price,
            size=size,
            cost=cost,
            fee=fee,
        )

        # Track position
        if token_id not in self.positions:
            self.positions[token_id] = {
                "size": 0.0,
                "cost_basis": 0.0,
            }

        position = self.positions[token_id]
        position["size"] += size
        position["cost_basis"] += cost

        return {
            "order_id": order_id,
            "status": "FILLED",
            "fillPrice": price,
            "size": size,
            "cost": cost,
            "fee": fee,
            "token_id": token_id,
        }

    async def execute_sell(
        self,
        token_id: str,
        price: float,
        size: float,
        order_type: OrderType = OrderType.GTC,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Simulate a sell order execution.

        Args:
            token_id: Token ID to sell
            price: Limit price
            size: Number of shares
            order_type: Order type
            **kwargs: Additional order parameters

        Returns:
            Simulated order response with FILLED status
        """
        order_id = f"PAPER-{uuid.uuid4().hex[:8]}"
        proceeds = price * size
        fee = price * (1.0 - price) * self.settings.fees.fee_rate * size
        net_proceeds = proceeds - fee

        log.info(
            "paper_sell_executed",
            order_id=order_id,
            token_id=token_id,
            price=price,
            size=size,
            proceeds=proceeds,
            fee=fee,
            net_proceeds=net_proceeds,
        )

        # Update position
        if token_id in self.positions:
            position = self.positions[token_id]
            position["size"] -= size
            if position["size"] <= 0:
                del self.positions[token_id]

        return {
            "order_id": order_id,
            "status": "FILLED",
            "fillPrice": price,
            "size": size,
            "proceeds": proceeds,
            "fee": fee,
            "net_proceeds": net_proceeds,
            "token_id": token_id,
        }

    def get_position(self, token_id: str) -> dict[str, Any] | None:
        """
        Get current position for a token.

        Args:
            token_id: Token ID

        Returns:
            Position data or None if no position
        """
        return self.positions.get(token_id)

    def get_all_positions(self) -> dict[str, dict[str, Any]]:
        """
        Get all open paper positions.

        Returns:
            Dictionary of token_id -> position data
        """
        return self.positions.copy()
