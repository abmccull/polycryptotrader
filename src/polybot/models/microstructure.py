"""Order book analytics and market microstructure analysis."""

from __future__ import annotations

from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class MicrostructureAnalyzer:
    """
    Stateless analyzer for order book microstructure metrics.

    All methods take order book data as arguments. Book format:
    - bids: list[(price, size)] sorted descending by price
    - asks: list[(price, size)] sorted ascending by price
    """

    def half_spread(
        self,
        bids: list[tuple[float, float]],
        asks: list[tuple[float, float]],
    ) -> float:
        """
        Calculate half of the bid-ask spread.

        Args:
            bids: List of (price, size) tuples, best bid first
            asks: List of (price, size) tuples, best ask first

        Returns:
            Half spread (best_ask - best_bid) / 2
        """
        if not bids or not asks:
            logger.warning("half_spread_empty_book", has_bids=bool(bids), has_asks=bool(asks))
            return 0.0

        best_bid = bids[0][0]
        best_ask = asks[0][0]

        spread = (best_ask - best_bid) / 2

        return spread

    def mid_price(
        self,
        bids: list[tuple[float, float]],
        asks: list[tuple[float, float]],
    ) -> float:
        """
        Calculate mid-market price.

        Args:
            bids: List of (price, size) tuples
            asks: List of (price, size) tuples

        Returns:
            Mid price (best_ask + best_bid) / 2
        """
        if not bids or not asks:
            logger.warning("mid_price_empty_book", has_bids=bool(bids), has_asks=bool(asks))
            return 0.0

        best_bid = bids[0][0]
        best_ask = asks[0][0]

        mid = (best_ask + best_bid) / 2

        return mid

    def book_imbalance(
        self,
        bids: list[tuple[float, float]],
        asks: list[tuple[float, float]],
        depth: int = 5,
    ) -> float:
        """
        Calculate order book imbalance for top N levels.

        Imbalance = (bid_volume - ask_volume) / (bid_volume + ask_volume)

        Args:
            bids: List of (price, size) tuples
            asks: List of (price, size) tuples
            depth: Number of levels to include

        Returns:
            Imbalance in [-1, 1] where:
            - +1 means all volume on bid side (buying pressure)
            - -1 means all volume on ask side (selling pressure)
            -  0 means balanced
        """
        bid_volume = sum(size for _, size in bids[:depth])
        ask_volume = sum(size for _, size in asks[:depth])

        total_volume = bid_volume + ask_volume

        if total_volume == 0:
            logger.warning("book_imbalance_no_volume", depth=depth)
            return 0.0

        imbalance = (bid_volume - ask_volume) / total_volume

        return imbalance

    def market_impact(
        self,
        size: float,
        asks: list[tuple[float, float]],
    ) -> float:
        """
        Calculate market impact by walking the ask side of the book.

        Args:
            size: Order size in shares to fill
            asks: List of (price, size) tuples

        Returns:
            Average fill price, or 0.0 if insufficient liquidity
        """
        if not asks or size <= 0:
            return 0.0

        remaining = size
        total_cost = 0.0

        for price, level_size in asks:
            if remaining <= 0:
                break

            filled = min(remaining, level_size)
            total_cost += filled * price
            remaining -= filled

        if remaining > 0:
            # Insufficient liquidity
            logger.warning(
                "market_impact_insufficient_liquidity",
                size=size,
                remaining=remaining,
            )
            return 0.0

        avg_price = total_cost / size

        logger.debug(
            "market_impact_computed",
            size=size,
            avg_price=avg_price,
        )

        return avg_price

    def effective_price(
        self,
        size: float,
        asks: list[tuple[float, float]],
    ) -> float:
        """
        Calculate effective execution price for a given order size.

        This is an alias for market_impact for semantic clarity.

        Args:
            size: Order size in shares
            asks: List of (price, size) tuples

        Returns:
            Average execution price
        """
        return self.market_impact(size, asks)

    def visible_depth(
        self,
        bids_or_asks: list[tuple[float, float]],
        levels: int = 10,
    ) -> float:
        """
        Calculate total USDC depth for top N levels.

        Args:
            bids_or_asks: List of (price, size) tuples
            levels: Number of levels to sum

        Returns:
            Total USDC value of visible liquidity
        """
        total_usdc = sum(
            price * size for price, size in bids_or_asks[:levels]
        )

        return total_usdc
