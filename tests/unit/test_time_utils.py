"""Unit tests for 15-minute window helpers."""

from __future__ import annotations

from polybot.market_sync.slug_generator import window_start_for_time
from polybot.utils.time_utils import (
    WINDOW_SECONDS,
    format_window,
    seconds_to_expiry,
    tau_annualized,
    window_start_to_datetime,
)


class TestTimeUtils:
    def test_window_seconds(self) -> None:
        assert WINDOW_SECONDS == 900

    def test_tau_annualized(self) -> None:
        year = 365.25 * 24 * 3600
        assert tau_annualized(year) == 1.0
        assert tau_annualized(0) == 0.0

    def test_window_datetime_and_format(self) -> None:
        window = 1_739_289_600
        dt = window_start_to_datetime(window)
        assert dt.tzinfo is not None
        formatted = format_window(window)
        assert formatted.endswith("Z")
        assert "T" in formatted

    def test_seconds_to_expiry_non_negative(self) -> None:
        window = window_start_for_time(1_739_289_650.0)
        remaining = seconds_to_expiry(window)
        assert remaining >= 0.0
