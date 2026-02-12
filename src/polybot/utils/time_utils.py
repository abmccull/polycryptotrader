"""UTC helpers and 15-minute window boundary math."""

from __future__ import annotations

import time
from datetime import datetime, timezone

WINDOW_SECONDS = 900  # 15 minutes


def utc_now() -> datetime:
    """Current UTC time."""
    return datetime.now(timezone.utc)


def utc_timestamp() -> float:
    """Current UTC timestamp in seconds."""
    return time.time()


def current_window_start() -> int:
    """Unix timestamp of the current 15-min window start."""
    return int(time.time()) // WINDOW_SECONDS * WINDOW_SECONDS


def next_window_start() -> int:
    """Unix timestamp of the next 15-min window start."""
    return current_window_start() + WINDOW_SECONDS


def seconds_to_expiry(window_start: int) -> float:
    """Seconds remaining until a window expires."""
    expiry = window_start + WINDOW_SECONDS
    return max(0.0, expiry - time.time())


def window_start_to_datetime(window_start: int) -> datetime:
    """Convert a window start timestamp to UTC datetime."""
    return datetime.fromtimestamp(window_start, tz=timezone.utc)


def tau_annualized(seconds_remaining: float) -> float:
    """Convert seconds remaining to annualized time fraction for GBM."""
    return seconds_remaining / (365.25 * 24 * 3600)


def format_window(window_start: int) -> str:
    """Human-readable window string like '2026-02-11T14:15Z'."""
    dt = window_start_to_datetime(window_start)
    return dt.strftime("%Y-%m-%dT%H:%MZ")
