"""Settlement buffer: prevents trading near market resolution."""

from __future__ import annotations

from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class SettlementBuffer:
    """
    Prevents trading too close to market expiration/resolution.

    This avoids:
    - Last-second trades with high slippage
    - Orders that may not fill before resolution
    - Positions that resolve immediately after entry
    """

    def __init__(self, buffer_s: float = 15.0) -> None:
        """
        Initialize settlement buffer.

        Args:
            buffer_s: Buffer time in seconds (default 15s)
        """
        self.buffer_s = buffer_s

        logger.info(
            "settlement_buffer_initialized",
            buffer_s=buffer_s,
        )

    def should_block(
        self,
        time_to_expiry_s: float,
        buffer_s: float | None = None,
    ) -> bool:
        """
        Check if trading should be blocked due to proximity to resolution.

        Args:
            time_to_expiry_s: Time remaining until expiry (seconds)
            buffer_s: Override buffer time (optional)

        Returns:
            True if trading should be blocked, False otherwise
        """
        buffer = buffer_s if buffer_s is not None else self.buffer_s

        # Block if time remaining is less than buffer
        should_block = time_to_expiry_s < buffer

        if should_block:
            logger.debug(
                "trading_blocked_by_settlement_buffer",
                time_to_expiry_s=time_to_expiry_s,
                buffer_s=buffer,
            )
        else:
            logger.debug(
                "trading_allowed_by_settlement_buffer",
                time_to_expiry_s=time_to_expiry_s,
                buffer_s=buffer,
            )

        return should_block

    def should_cancel_resting(
        self,
        time_to_expiry_s: float,
        buffer_s: float | None = None,
    ) -> bool:
        """
        Check if resting orders should be cancelled due to proximity to resolution.

        Uses same logic as should_block - cancel resting orders when we would
        block new orders.

        Args:
            time_to_expiry_s: Time remaining until expiry (seconds)
            buffer_s: Override buffer time (optional)

        Returns:
            True if resting orders should be cancelled, False otherwise
        """
        buffer = buffer_s if buffer_s is not None else self.buffer_s

        should_cancel = time_to_expiry_s < buffer

        if should_cancel:
            logger.debug(
                "should_cancel_resting_orders",
                time_to_expiry_s=time_to_expiry_s,
                buffer_s=buffer,
            )
        else:
            logger.debug(
                "resting_orders_ok",
                time_to_expiry_s=time_to_expiry_s,
                buffer_s=buffer,
            )

        return should_cancel

    def time_until_buffer(self, time_to_expiry_s: float) -> float:
        """
        Calculate time until settlement buffer is reached.

        Args:
            time_to_expiry_s: Time remaining until expiry (seconds)

        Returns:
            Seconds until buffer is reached (0 if already in buffer)
        """
        if time_to_expiry_s <= self.buffer_s:
            return 0.0

        return time_to_expiry_s - self.buffer_s
