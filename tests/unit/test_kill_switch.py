"""Unit tests for kill switch."""

from __future__ import annotations

import time

import pytest

from polybot.config import Settings
from polybot.risk.kill_switch import KillSwitch


@pytest.fixture
def settings() -> Settings:
    """Create test settings."""
    from polybot.config import RiskConfig

    return Settings(
        risk=RiskConfig(
            data_latency_max_ms=500,
            max_drawdown_pct=0.25,
        ),
    )


@pytest.fixture
def kill_switch(settings: Settings) -> KillSwitch:
    """Create kill switch instance."""
    return KillSwitch(settings)


class TestKillSwitch:
    """Tests for KillSwitch class."""

    def test_initialization(self, kill_switch: KillSwitch) -> None:
        """Test kill switch initializes correctly."""
        assert kill_switch.max_latency_ms == 500
        assert kill_switch.max_drawdown_pct == 0.25
        assert not kill_switch.is_halted
        assert not kill_switch.binance_connected
        assert not kill_switch.polymarket_connected

    def test_check_not_connected(self, kill_switch: KillSwitch) -> None:
        """Test check fails when feeds not connected."""
        safe, reason = kill_switch.check()

        assert not safe
        assert "not connected" in reason.lower()

    def test_check_binance_stale(self, kill_switch: KillSwitch) -> None:
        """Test check fails when Binance data is stale."""
        # Connect both feeds
        now_ms = int(time.time() * 1000)
        kill_switch.update_binance_ts(now_ms - 1000)  # 1000ms old
        kill_switch.update_polymarket_ts(now_ms)

        safe, reason = kill_switch.check()

        assert not safe
        assert "binance" in reason.lower()
        assert "stale" in reason.lower()

    def test_check_polymarket_stale(self, kill_switch: KillSwitch) -> None:
        """Test check fails when Polymarket data is stale."""
        # Connect both feeds
        now_ms = int(time.time() * 1000)
        kill_switch.update_binance_ts(now_ms)
        kill_switch.update_polymarket_ts(now_ms - 1000)  # 1000ms old

        safe, reason = kill_switch.check()

        assert not safe
        assert "polymarket" in reason.lower()
        assert "stale" in reason.lower()

    def test_check_drawdown_exceeded(self, kill_switch: KillSwitch) -> None:
        """Test check fails when drawdown exceeds threshold."""
        # Connect both feeds with fresh data
        now_ms = int(time.time() * 1000)
        kill_switch.update_binance_ts(now_ms)
        kill_switch.update_polymarket_ts(now_ms)

        # Set drawdown above threshold
        kill_switch.update_drawdown(0.30)  # 30% > 25% threshold

        safe, reason = kill_switch.check()

        assert not safe
        assert "drawdown" in reason.lower()

    def test_check_passes_fresh_data(self, kill_switch: KillSwitch) -> None:
        """Test check passes when all data is fresh."""
        # Connect both feeds with fresh data
        now_ms = int(time.time() * 1000)
        kill_switch.update_binance_ts(now_ms - 100)  # 100ms old (< 500ms)
        kill_switch.update_polymarket_ts(now_ms - 100)

        # Set reasonable drawdown
        kill_switch.update_drawdown(0.10)

        safe, reason = kill_switch.check()

        assert safe
        assert reason == ""

    def test_manual_halt(self, kill_switch: KillSwitch) -> None:
        """Test manual halt functionality."""
        # Setup fresh data
        now_ms = int(time.time() * 1000)
        kill_switch.update_binance_ts(now_ms)
        kill_switch.update_polymarket_ts(now_ms)
        kill_switch.update_drawdown(0.10)

        # Should pass initially
        safe, _ = kill_switch.check()
        assert safe

        # Manually halt
        kill_switch.halt()
        assert kill_switch.is_halted

        # Should fail now
        safe, reason = kill_switch.check()
        assert not safe
        assert "manual halt" in reason.lower()

    def test_manual_resume(self, kill_switch: KillSwitch) -> None:
        """Test manual resume functionality."""
        # Setup and halt
        now_ms = int(time.time() * 1000)
        kill_switch.update_binance_ts(now_ms)
        kill_switch.update_polymarket_ts(now_ms)
        kill_switch.halt()

        # Verify halted
        assert kill_switch.is_halted
        safe, _ = kill_switch.check()
        assert not safe

        # Resume
        kill_switch.resume()
        assert not kill_switch.is_halted

        # Should pass now
        safe, reason = kill_switch.check()
        assert safe

    def test_update_binance_ts(self, kill_switch: KillSwitch) -> None:
        """Test updating Binance timestamp."""
        ts = int(time.time() * 1000)
        kill_switch.update_binance_ts(ts)

        assert kill_switch.last_binance_ts_ms == ts
        assert kill_switch.binance_connected

    def test_update_polymarket_ts(self, kill_switch: KillSwitch) -> None:
        """Test updating Polymarket timestamp."""
        ts = int(time.time() * 1000)
        kill_switch.update_polymarket_ts(ts)

        assert kill_switch.last_polymarket_ts_ms == ts
        assert kill_switch.polymarket_connected

    def test_update_drawdown(self, kill_switch: KillSwitch) -> None:
        """Test updating drawdown."""
        kill_switch.update_drawdown(0.15)

        assert kill_switch.current_drawdown_pct == 0.15

    def test_reset_connections(self, kill_switch: KillSwitch) -> None:
        """Test resetting connection status."""
        # Connect feeds
        now_ms = int(time.time() * 1000)
        kill_switch.update_binance_ts(now_ms)
        kill_switch.update_polymarket_ts(now_ms)

        assert kill_switch.binance_connected
        assert kill_switch.polymarket_connected

        # Reset
        kill_switch.reset_connections()

        assert not kill_switch.binance_connected
        assert not kill_switch.polymarket_connected

    def test_check_boundary_latency(self, kill_switch: KillSwitch, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test check at exact latency boundary."""
        frozen_now = 1_700_000_000.000
        monkeypatch.setattr(time, "time", lambda: frozen_now)
        now_ms = int(frozen_now * 1000)
        kill_switch.update_binance_ts(now_ms - 500)  # Exactly 500ms
        kill_switch.update_polymarket_ts(now_ms - 500)
        kill_switch.update_drawdown(0.10)

        safe, reason = kill_switch.check()

        # At exactly 500ms, should pass (not strictly greater)
        assert safe
        assert reason == ""

    def test_check_boundary_drawdown(self, kill_switch: KillSwitch) -> None:
        """Test check at exact drawdown boundary."""
        # Setup fresh data
        now_ms = int(time.time() * 1000)
        kill_switch.update_binance_ts(now_ms)
        kill_switch.update_polymarket_ts(now_ms)

        # Set drawdown at exactly threshold
        kill_switch.update_drawdown(0.25)  # Exactly 25%

        safe, reason = kill_switch.check()

        # At exactly 25%, should fail (>= threshold)
        assert not safe
        assert "drawdown" in reason.lower()
