"""Order type selection for Polymarket CLOB."""

from __future__ import annotations

from enum import Enum


class OrderType(Enum):
    """Order types supported by Polymarket CLOB."""

    GTC = "GTC"  # Good Till Cancel (maker, earn rebates)
    GTD = "GTD"  # Good Till Date
    FOK = "FOK"  # Fill Or Kill (immediate)


def select_order_type(
    strategy_name: str,
    time_to_expiry_s: float,
    settlement_buffer_s: float = 15,
) -> OrderType:
    """
    Select order type based on strategy and time constraints.

    Args:
        strategy_name: Strategy identifier (threshold, relative_value, vol_regime, latency_edge)
        time_to_expiry_s: Seconds until market expires
        settlement_buffer_s: Buffer before expiry for GTD orders

    Returns:
        OrderType: Selected order type

    Rules:
        - latency_edge -> FOK (immediate fill needed)
        - threshold, relative_value, vol_regime -> GTC (maker rebates)
        - GTD when time_to_expiry < 120s and we want auto-expiry at market_expiry - buffer
    """
    # Latency edge strategies need immediate fills
    if strategy_name == "latency_edge":
        return OrderType.FOK

    # Near expiry, use GTD to auto-cancel before settlement
    if time_to_expiry_s < 120:
        return OrderType.GTD

    # Default: GTC for maker rebates
    return OrderType.GTC
