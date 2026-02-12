"""Unit tests for settlement buffer."""

from __future__ import annotations

import pytest

from polybot.risk.settlement_buffer import SettlementBuffer


@pytest.fixture
def buffer() -> SettlementBuffer:
    """Create settlement buffer instance."""
    return SettlementBuffer(buffer_s=15.0)


class TestSettlementBuffer:
    """Tests for SettlementBuffer class."""

    def test_initialization(self, buffer: SettlementBuffer) -> None:
        """Test settlement buffer initializes correctly."""
        assert buffer.buffer_s == 15.0

    def test_should_block_below_threshold(self, buffer: SettlementBuffer) -> None:
        """Test blocks when time remaining is below threshold."""
        # 10 seconds < 15 second buffer
        should_block = buffer.should_block(time_to_expiry_s=10.0)

        assert should_block

    def test_should_block_above_threshold(self, buffer: SettlementBuffer) -> None:
        """Test allows when time remaining is above threshold."""
        # 30 seconds > 15 second buffer
        should_block = buffer.should_block(time_to_expiry_s=30.0)

        assert not should_block

    def test_should_block_exact_boundary(self, buffer: SettlementBuffer) -> None:
        """Test behavior at exact boundary."""
        # Exactly 15 seconds
        should_block = buffer.should_block(time_to_expiry_s=15.0)

        # At exactly buffer time, should not block (not strictly less)
        assert not should_block

    def test_should_block_zero_time(self, buffer: SettlementBuffer) -> None:
        """Test blocks when time is zero."""
        should_block = buffer.should_block(time_to_expiry_s=0.0)

        assert should_block

    def test_should_block_negative_time(self, buffer: SettlementBuffer) -> None:
        """Test blocks when time is negative (already expired)."""
        should_block = buffer.should_block(time_to_expiry_s=-5.0)

        assert should_block

    def test_should_block_with_override(self, buffer: SettlementBuffer) -> None:
        """Test can override buffer time."""
        # 20 seconds with default 15s buffer -> allow
        # 20 seconds with 25s buffer -> block

        # Default behavior (15s buffer)
        assert not buffer.should_block(time_to_expiry_s=20.0)

        # Override with 25s buffer
        assert buffer.should_block(time_to_expiry_s=20.0, buffer_s=25.0)

    def test_should_cancel_resting_below_threshold(
        self, buffer: SettlementBuffer
    ) -> None:
        """Test cancels resting orders when below threshold."""
        # 10 seconds < 15 second buffer
        should_cancel = buffer.should_cancel_resting(time_to_expiry_s=10.0)

        assert should_cancel

    def test_should_cancel_resting_above_threshold(
        self, buffer: SettlementBuffer
    ) -> None:
        """Test keeps resting orders when above threshold."""
        # 30 seconds > 15 second buffer
        should_cancel = buffer.should_cancel_resting(time_to_expiry_s=30.0)

        assert not should_cancel

    def test_should_cancel_resting_exact_boundary(
        self, buffer: SettlementBuffer
    ) -> None:
        """Test resting order behavior at exact boundary."""
        # Exactly 15 seconds
        should_cancel = buffer.should_cancel_resting(time_to_expiry_s=15.0)

        # At exactly buffer time, should not cancel (not strictly less)
        assert not should_cancel

    def test_should_cancel_resting_with_override(
        self, buffer: SettlementBuffer
    ) -> None:
        """Test can override buffer time for resting orders."""
        # 20 seconds with default 15s buffer -> keep
        # 20 seconds with 30s buffer -> cancel

        # Default behavior (15s buffer)
        assert not buffer.should_cancel_resting(time_to_expiry_s=20.0)

        # Override with 30s buffer
        assert buffer.should_cancel_resting(time_to_expiry_s=20.0, buffer_s=30.0)

    def test_time_until_buffer_far_away(self, buffer: SettlementBuffer) -> None:
        """Test time until buffer when far from expiry."""
        # 100 seconds until expiry, 15 second buffer
        # Should be 85 seconds until buffer
        time_until = buffer.time_until_buffer(time_to_expiry_s=100.0)

        assert time_until == 85.0

    def test_time_until_buffer_inside(self, buffer: SettlementBuffer) -> None:
        """Test time until buffer when already inside buffer."""
        # 10 seconds until expiry, 15 second buffer
        # Already in buffer, should return 0
        time_until = buffer.time_until_buffer(time_to_expiry_s=10.0)

        assert time_until == 0.0

    def test_time_until_buffer_exact(self, buffer: SettlementBuffer) -> None:
        """Test time until buffer at exact boundary."""
        # Exactly 15 seconds until expiry
        # Should return 0 (at the buffer)
        time_until = buffer.time_until_buffer(time_to_expiry_s=15.0)

        assert time_until == 0.0

    def test_time_until_buffer_one_second(self, buffer: SettlementBuffer) -> None:
        """Test time until buffer with one second margin."""
        # 16 seconds until expiry, 15 second buffer
        # Should be 1 second until buffer
        time_until = buffer.time_until_buffer(time_to_expiry_s=16.0)

        assert time_until == 1.0

    def test_custom_buffer_initialization(self) -> None:
        """Test initialization with custom buffer time."""
        custom_buffer = SettlementBuffer(buffer_s=30.0)

        assert custom_buffer.buffer_s == 30.0

        # 25 seconds < 30 second buffer -> should block
        assert custom_buffer.should_block(time_to_expiry_s=25.0)

        # 35 seconds > 30 second buffer -> should not block
        assert not custom_buffer.should_block(time_to_expiry_s=35.0)
