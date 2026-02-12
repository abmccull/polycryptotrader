"""Unit tests for fee calculator."""

from __future__ import annotations

import pytest

from polybot.models.fee_calculator import FeeCalculator


class TestFeeCalculator:
    """Test suite for FeeCalculator."""

    @pytest.fixture
    def calculator(self):
        """Create a fee calculator with standard rates."""
        return FeeCalculator(fee_rate=0.0625, maker_rebate_rate=0.001)

    def test_taker_fee_at_fifty_percent(self, calculator):
        """Test fee at p=0.50 (maximum)."""
        p = 0.50
        fee = calculator.taker_fee(p)

        # fee = 0.50 * 0.50 * 0.0625 = 0.015625
        assert fee == pytest.approx(0.015625)

    def test_taker_fee_at_ten_percent(self, calculator):
        """Test fee at p=0.10."""
        p = 0.10
        fee = calculator.taker_fee(p)

        # fee = 0.10 * 0.90 * 0.0625 = 0.005625
        assert fee == pytest.approx(0.005625)

    def test_taker_fee_at_ninety_percent(self, calculator):
        """Test fee at p=0.90."""
        p = 0.90
        fee = calculator.taker_fee(p)

        # fee = 0.90 * 0.10 * 0.0625 = 0.005625
        assert fee == pytest.approx(0.005625)

    def test_fee_symmetry(self, calculator):
        """Test that fee(p) == fee(1-p)."""
        p = 0.30
        fee_p = calculator.taker_fee(p)
        fee_complement = calculator.taker_fee(1 - p)

        assert fee_p == pytest.approx(fee_complement)

    def test_fee_at_extremes(self, calculator):
        """Test fees near 0 and 1."""
        fee_near_zero = calculator.taker_fee(0.01)
        fee_near_one = calculator.taker_fee(0.99)

        # Both should be very small
        assert fee_near_zero < 0.001
        assert fee_near_one < 0.001

    def test_fee_maximum_at_midpoint(self, calculator):
        """Test that fee is maximized at p=0.50."""
        fee_50 = calculator.taker_fee(0.50)
        fee_40 = calculator.taker_fee(0.40)
        fee_60 = calculator.taker_fee(0.60)
        fee_30 = calculator.taker_fee(0.30)

        assert fee_50 > fee_40
        assert fee_50 > fee_60
        assert fee_50 > fee_30

    def test_maker_rebate(self, calculator):
        """Test maker rebate calculation."""
        size = 100.0
        rebate = calculator.maker_rebate(size)

        # rebate = 100 * 0.001 = 0.10
        assert rebate == pytest.approx(0.10)

    def test_maker_rebate_zero_size(self, calculator):
        """Test maker rebate with zero size."""
        rebate = calculator.maker_rebate(0.0)
        assert rebate == 0.0

    def test_breakeven_edge(self, calculator):
        """Test breakeven edge calculation."""
        p = 0.50
        edge = calculator.breakeven_edge(p)
        fee = calculator.taker_fee(p)

        # For $1 payout, breakeven edge equals fee
        assert edge == pytest.approx(fee)

    def test_breakeven_edge_varies_with_price(self, calculator):
        """Test that breakeven edge varies with market price."""
        edge_10 = calculator.breakeven_edge(0.10)
        edge_50 = calculator.breakeven_edge(0.50)
        edge_90 = calculator.breakeven_edge(0.90)

        # Edge should be highest at p=0.50
        assert edge_50 > edge_10
        assert edge_50 > edge_90

    def test_effective_cost(self, calculator):
        """Test effective cost calculation."""
        p = 0.50
        half_spread = 0.01

        cost = calculator.effective_cost(p, half_spread)
        fee = calculator.taker_fee(p)

        assert cost == pytest.approx(fee + half_spread)

    def test_effective_cost_with_zero_spread(self, calculator):
        """Test effective cost with no spread."""
        p = 0.50
        cost = calculator.effective_cost(p, 0.0)
        fee = calculator.taker_fee(p)

        assert cost == pytest.approx(fee)

    def test_net_ev_positive(self, calculator):
        """Test positive expected value."""
        pi_true = 0.60
        market_price = 0.50

        ev = calculator.net_ev(pi_true, market_price)

        # ev = 0.60 - 0.50 - fee(0.50)
        # fee(0.50) = 0.015625
        # ev = 0.10 - 0.015625 = 0.084375
        expected_ev = pi_true - market_price - calculator.taker_fee(market_price)
        assert ev == pytest.approx(expected_ev)
        assert ev > 0

    def test_net_ev_negative(self, calculator):
        """Test negative expected value."""
        pi_true = 0.40
        market_price = 0.50

        ev = calculator.net_ev(pi_true, market_price)

        # ev = 0.40 - 0.50 - fee(0.50) = -0.10 - 0.015625 = -0.115625
        expected_ev = pi_true - market_price - calculator.taker_fee(market_price)
        assert ev == pytest.approx(expected_ev)
        assert ev < 0

    def test_net_ev_breakeven(self, calculator):
        """Test breakeven case where edge equals fee."""
        market_price = 0.50
        fee = calculator.taker_fee(market_price)
        pi_true = market_price + fee

        ev = calculator.net_ev(pi_true, market_price)

        # Should be approximately zero
        assert ev == pytest.approx(0.0, abs=1e-6)

    def test_net_ev_zero_probability(self, calculator):
        """Test with zero true probability."""
        pi_true = 0.0
        market_price = 0.50

        ev = calculator.net_ev(pi_true, market_price)

        # ev = 0 - 0.50 - fee(0.50) = very negative
        assert ev < -0.50

    def test_net_ev_certain_outcome(self, calculator):
        """Test with certain outcome (pi=1.0)."""
        pi_true = 1.0
        market_price = 0.50

        ev = calculator.net_ev(pi_true, market_price)

        # ev = 1.0 - 0.50 - fee(0.50) = 0.50 - 0.015625 = 0.484375
        expected_ev = 1.0 - market_price - calculator.taker_fee(market_price)
        assert ev == pytest.approx(expected_ev)
        assert ev > 0.45

    def test_fee_rate_impact(self):
        """Test that higher fee rate increases fees."""
        calc_low = FeeCalculator(fee_rate=0.01, maker_rebate_rate=0.001)
        calc_high = FeeCalculator(fee_rate=0.10, maker_rebate_rate=0.001)

        p = 0.50
        fee_low = calc_low.taker_fee(p)
        fee_high = calc_high.taker_fee(p)

        assert fee_high > fee_low

    def test_maker_rebate_rate_impact(self):
        """Test that higher rebate rate increases rebates."""
        calc_low = FeeCalculator(fee_rate=0.0625, maker_rebate_rate=0.0001)
        calc_high = FeeCalculator(fee_rate=0.0625, maker_rebate_rate=0.01)

        size = 100.0
        rebate_low = calc_low.maker_rebate(size)
        rebate_high = calc_high.maker_rebate(size)

        assert rebate_high > rebate_low
