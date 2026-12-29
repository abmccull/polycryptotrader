"""Thread-safe ring buffer for storing price tick data."""

import math
import threading
from collections import deque

from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class PriceBuffer:
    """Lock-free ring buffer for tick data with thread-safe access."""

    def __init__(self, maxlen: int = 10000):
        """
        Initialize price buffer.

        Args:
            maxlen: Maximum number of ticks to store
        """
        self._buffer: deque[tuple[float, int]] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._maxlen = maxlen
        logger.info("price_buffer_initialized", maxlen=maxlen)

    def push(self, price: float, timestamp_ms: int) -> None:
        """
        Push a new price tick to the buffer.

        Args:
            price: Price value
            timestamp_ms: Timestamp in milliseconds
        """
        with self._lock:
            self._buffer.append((price, timestamp_ms))

    def get_last(self) -> tuple[float, int] | None:
        """
        Get the most recent price tick.

        Returns:
            Tuple of (price, timestamp_ms) or None if buffer is empty
        """
        with self._lock:
            if not self._buffer:
                return None
            last = self._buffer[-1]
            return (float(last[0]), int(last[1]))

    def get_prices(self, n: int) -> list[float]:
        """
        Get the last n prices.

        Args:
            n: Number of prices to retrieve

        Returns:
            List of prices (most recent last), may be shorter than n if buffer has fewer items
        """
        with self._lock:
            if not self._buffer:
                return []
            # Get last n items
            start_idx = max(0, len(self._buffer) - n)
            return [price for price, _ in list(self._buffer)[start_idx:]]

    def get_returns(self, n: int) -> list[float]:
        """
        Calculate log returns for the last n prices.

        Args:
            n: Number of returns to calculate (requires n+1 prices)

        Returns:
            List of log returns, may be shorter than n if insufficient data
        """
        prices = self.get_prices(n + 1)
        if len(prices) < 2:
            return []

        returns = []
        for i in range(1, len(prices)):
            if prices[i - 1] > 0 and prices[i] > 0:
                log_return = math.log(prices[i] / prices[i - 1])
                returns.append(log_return)
            else:
                logger.warning(
                    "invalid_price_for_return",
                    prev_price=prices[i - 1],
                    curr_price=prices[i],
                )

        return returns

    def __len__(self) -> int:
        """Return current number of items in buffer."""
        with self._lock:
            return len(self._buffer)

    def clear(self) -> None:
        """Clear all data from buffer."""
        with self._lock:
            self._buffer.clear()
            logger.info("price_buffer_cleared")
