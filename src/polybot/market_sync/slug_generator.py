"""15-minute window slug generation for Polymarket markets."""

import time
from typing import Optional


def window_start_for_time(t: float) -> int:
    """
    Calculate the 15-minute window start timestamp for a given time.

    Args:
        t: Unix timestamp (seconds)

    Returns:
        Unix timestamp (seconds) of the window start, aligned to 15-minute boundary
    """
    return int(t // 900) * 900


def current_slug(coin: str) -> str:
    """
    Generate a slug for the current 15-minute window.

    Args:
        coin: Coin symbol (e.g., "BTC", "ETH")

    Returns:
        Slug string in format: "btc-above-15m-1739289600"
    """
    now = time.time()
    window_start = window_start_for_time(now)
    coin_lower = coin.lower()
    return f"{coin_lower}-above-15m-{window_start}"


def time_to_expiry_s(window_start: int) -> float:
    """
    Calculate seconds until window expiry.

    Args:
        window_start: Window start timestamp (seconds)

    Returns:
        Seconds remaining until window expires (window_start + 900 - now)
    """
    now = time.time()
    expiry = window_start + 900
    return max(0.0, expiry - now)


def is_window_active(window_start: int, buffer_seconds: int = 0) -> bool:
    """
    Check if a window is currently active.

    Args:
        window_start: Window start timestamp (seconds)
        buffer_seconds: Optional buffer time before expiry to consider window inactive

    Returns:
        True if window is active, False if expired or not yet started
    """
    now = time.time()
    window_end = window_start + 900 - buffer_seconds
    return window_start <= now < window_end


def next_window_start(current_time: Optional[float] = None) -> int:
    """
    Calculate the start time of the next 15-minute window.

    Args:
        current_time: Optional timestamp (defaults to now)

    Returns:
        Unix timestamp of next window start
    """
    if current_time is None:
        current_time = time.time()
    current_window = window_start_for_time(current_time)
    return current_window + 900


def slug_from_window(coin: str, window_start: int, direction: str = "above") -> str:
    """
    Generate a slug for a specific window and direction.

    Args:
        coin: Coin symbol (e.g., "BTC", "ETH")
        window_start: Window start timestamp (seconds)
        direction: "above" or "below"

    Returns:
        Slug string in format: "btc-above-15m-1739289600"
    """
    coin_lower = coin.lower()
    direction_lower = direction.lower()
    return f"{coin_lower}-{direction_lower}-15m-{window_start}"
