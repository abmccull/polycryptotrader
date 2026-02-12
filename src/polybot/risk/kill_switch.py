"""Kill switch: data feed health monitor and emergency halt."""

from __future__ import annotations

import time

from polybot.config import Settings
from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class KillSwitch:
    """
    Monitors data feed health and portfolio state.

    Halts trading if:
    - Binance data is stale (> max latency)
    - Polymarket data is stale (> max latency)
    - Drawdown exceeds max threshold
    - Manual halt is triggered

    This is a critical safety component that prevents trading
    with stale data or during adverse conditions.
    """

    def __init__(self, settings: Settings) -> None:
        """
        Initialize kill switch.

        Args:
            settings: Application settings
        """
        self.settings = settings
        self.max_latency_ms = settings.risk.data_latency_max_ms
        self.max_drawdown_pct = settings.risk.max_drawdown_pct

        # Last update timestamps (milliseconds)
        self.last_binance_ts_ms: int = 0
        self.last_polymarket_ts_ms: int = 0

        # Current drawdown
        self.current_drawdown_pct: float = 0.0

        # Manual halt flag
        self._is_halted: bool = False

        # Connection status
        self.binance_connected: bool = False
        self.polymarket_connected: bool = False

        logger.info(
            "kill_switch_initialized",
            max_latency_ms=self.max_latency_ms,
            max_drawdown_pct=self.max_drawdown_pct,
        )

    def update_binance_ts(self, ts_ms: int) -> None:
        """
        Update last Binance message timestamp.

        Args:
            ts_ms: Timestamp in milliseconds
        """
        self.last_binance_ts_ms = ts_ms
        self.binance_connected = True

        logger.debug(
            "binance_timestamp_updated",
            ts_ms=ts_ms,
        )

    def update_polymarket_ts(self, ts_ms: int) -> None:
        """
        Update last Polymarket message timestamp.

        Args:
            ts_ms: Timestamp in milliseconds
        """
        self.last_polymarket_ts_ms = ts_ms
        self.polymarket_connected = True

        logger.debug(
            "polymarket_timestamp_updated",
            ts_ms=ts_ms,
        )

    def update_drawdown(self, pct: float) -> None:
        """
        Update current drawdown percentage.

        Args:
            pct: Drawdown as percentage (0.0 - 1.0)
        """
        self.current_drawdown_pct = pct

        logger.debug(
            "drawdown_updated",
            drawdown_pct=pct,
        )

    def check(self) -> tuple[bool, str]:
        """
        Check if trading is safe to proceed.

        Returns:
            Tuple of (safe, reason)
            - safe: True if all checks pass
            - reason: Empty string if safe, otherwise reason for halt
        """
        # Check manual halt
        if self._is_halted:
            return (False, "Manual halt active")

        # Check Binance connection
        if not self.binance_connected:
            return (False, "Binance not connected")

        # Check Polymarket connection
        if not self.polymarket_connected:
            return (False, "Polymarket not connected")

        # Get current time
        now_ms = int(time.time() * 1000)

        # Check Binance latency
        if self.last_binance_ts_ms > 0:
            binance_latency = now_ms - self.last_binance_ts_ms
            if binance_latency > self.max_latency_ms:
                logger.warning(
                    "binance_data_stale",
                    latency_ms=binance_latency,
                    max_latency_ms=self.max_latency_ms,
                )
                return (
                    False,
                    f"Binance data stale: {binance_latency}ms > {self.max_latency_ms}ms",
                )

        # Check Polymarket latency
        if self.last_polymarket_ts_ms > 0:
            polymarket_latency = now_ms - self.last_polymarket_ts_ms
            if polymarket_latency > self.max_latency_ms:
                logger.warning(
                    "polymarket_data_stale",
                    latency_ms=polymarket_latency,
                    max_latency_ms=self.max_latency_ms,
                )
                return (
                    False,
                    f"Polymarket data stale: {polymarket_latency}ms > {self.max_latency_ms}ms",
                )

        # Check drawdown
        if self.current_drawdown_pct >= self.max_drawdown_pct:
            logger.warning(
                "drawdown_exceeded",
                drawdown_pct=self.current_drawdown_pct,
                max_drawdown_pct=self.max_drawdown_pct,
            )
            return (
                False,
                f"Drawdown {self.current_drawdown_pct:.2%} >= {self.max_drawdown_pct:.2%}",
            )

        # All checks passed
        logger.debug(
            "kill_switch_check_passed",
            binance_latency_ms=now_ms - self.last_binance_ts_ms if self.last_binance_ts_ms > 0 else None,
            polymarket_latency_ms=now_ms - self.last_polymarket_ts_ms if self.last_polymarket_ts_ms > 0 else None,
            drawdown_pct=self.current_drawdown_pct,
        )

        return (True, "")

    def halt(self) -> None:
        """Manually halt trading."""
        self._is_halted = True
        logger.warning("kill_switch_manual_halt")

    def resume(self) -> None:
        """Resume trading after manual halt."""
        self._is_halted = False
        logger.info("kill_switch_manual_resume")

    @property
    def is_halted(self) -> bool:
        """Check if kill switch is in halted state."""
        return self._is_halted

    def reset_connections(self) -> None:
        """Reset connection status (for testing or reconnection)."""
        self.binance_connected = False
        self.polymarket_connected = False
        logger.info("kill_switch_connections_reset")
