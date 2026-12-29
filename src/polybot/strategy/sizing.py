"""Kelly criterion position sizing with clamps and liquidity caps."""

from __future__ import annotations

from polybot.strategy.base import BookSnapshot
from polybot.utils.logging import get_logger

logger = get_logger(__name__)


def compute_kelly_size(
    pi_true: float,
    market_price: float,
    fee_rate: float,
    bankroll: float,
    kelly_fraction: float = 0.25,
) -> float:
    """
    Compute Kelly criterion position size for binary market.

    Formula for binary markets:
    f* = (p*b - q) / b

    Where:
    - p = pi_true (probability of winning)
    - q = 1 - pi_true (probability of losing)
    - b = (1 - price) / price (odds)

    Then apply kelly_fraction (e.g., 0.25 for quarter-Kelly) and multiply by bankroll.

    Args:
        pi_true: Model probability of winning
        market_price: Current market price
        fee_rate: Trading fee rate (e.g., 0.0625 for 6.25%)
        bankroll: Total bankroll
        kelly_fraction: Fraction of full Kelly to use (default 0.25)

    Returns:
        Position size in dollars (can be 0 if no edge)
    """
    # Adjust market price for the Polymarket taker fee curve: p*(1-p)*fee_rate
    taker_fee = market_price * (1.0 - market_price) * fee_rate
    effective_price = market_price + taker_fee

    # Handle edge cases
    if effective_price >= 1.0:
        logger.debug(
            "kelly_no_edge_price_too_high",
            market_price=market_price,
            fee_rate=fee_rate,
            effective_price=effective_price,
        )
        return 0.0

    if effective_price <= 0.0:
        logger.warning(
            "kelly_invalid_price",
            market_price=market_price,
            fee_rate=fee_rate,
            effective_price=effective_price,
        )
        return 0.0

    if pi_true <= 0.0 or pi_true >= 1.0:
        logger.warning(
            "kelly_invalid_probability",
            pi_true=pi_true,
        )
        return 0.0

    # Calculate odds
    try:
        b = (1.0 - effective_price) / effective_price
    except ZeroDivisionError:
        logger.warning("kelly_zero_price", effective_price=effective_price)
        return 0.0

    # Calculate Kelly fraction
    p = pi_true
    q = 1.0 - pi_true

    try:
        f_star = (p * b - q) / b
    except ZeroDivisionError:
        logger.warning("kelly_zero_odds", b=b)
        return 0.0

    # Check if we have positive edge
    if f_star <= 0.0:
        logger.debug(
            "kelly_no_edge",
            pi_true=pi_true,
            effective_price=effective_price,
            f_star=f_star,
        )
        return 0.0

    # Apply Kelly fraction (quarter-Kelly, etc.)
    f_adjusted = f_star * kelly_fraction

    # Calculate position size
    size = f_adjusted * bankroll

    logger.debug(
        "kelly_size_computed",
        pi_true=pi_true,
        market_price=market_price,
        fee_rate=fee_rate,
        effective_price=effective_price,
        b=b,
        f_star=f_star,
        kelly_fraction=kelly_fraction,
        f_adjusted=f_adjusted,
        bankroll=bankroll,
        size=size,
    )

    return max(0.0, size)


def clamp_size(
    size: float,
    min_bet: float,
    max_bet: float,
    visible_depth: float,
    liquidity_cap: float,
) -> float:
    """
    Clamp position size to configured bounds and liquidity constraints.

    Rules:
    1. Must be >= min_bet
    2. Must be <= max_bet
    3. Must be <= liquidity_cap * visible_depth
    4. Return 0 if final size < min_bet

    Args:
        size: Raw position size from Kelly
        min_bet: Minimum allowed bet size
        max_bet: Maximum allowed bet size
        visible_depth: Total visible liquidity in order book
        liquidity_cap: Maximum fraction of visible depth to take (e.g., 0.60)

    Returns:
        Clamped position size (or 0 if below min_bet)
    """
    if size <= 0.0:
        return 0.0

    # Apply minimum bet
    if size < min_bet:
        logger.debug(
            "size_below_minimum",
            size=size,
            min_bet=min_bet,
        )
        return 0.0

    # Apply maximum bet
    clamped = min(size, max_bet)
    if clamped < size:
        logger.debug(
            "size_clamped_to_max",
            original_size=size,
            max_bet=max_bet,
            clamped=clamped,
        )

    # Apply liquidity cap
    max_liquidity_size = liquidity_cap * visible_depth
    if clamped > max_liquidity_size:
        logger.debug(
            "size_clamped_to_liquidity",
            original_size=clamped,
            visible_depth=visible_depth,
            liquidity_cap=liquidity_cap,
            max_liquidity_size=max_liquidity_size,
        )
        clamped = max_liquidity_size

    # Final check against minimum
    if clamped < min_bet:
        logger.debug(
            "size_below_minimum_after_clamp",
            clamped=clamped,
            min_bet=min_bet,
        )
        return 0.0

    return clamped


def calculate_visible_depth(
    book_snapshot: BookSnapshot,
    side: str,
) -> float:
    """
    Calculate visible liquidity depth from order book.

    Args:
        book_snapshot: BookSnapshot with bids/asks
        side: "BUY_YES" or "BUY_NO" (determines which side to check)

    Returns:
        Total visible depth in dollars
    """
    # For buy orders, we take from asks
    if side in ("BUY_YES", "BUY_NO"):
        orders = book_snapshot.asks
    else:
        orders = book_snapshot.bids

    # Sum up visible liquidity: price * size for each level
    depth = float(sum(price * size for price, size in orders))

    logger.debug(
        "visible_depth_calculated",
        side=side,
        num_levels=len(orders),
        depth=depth,
    )

    return depth
