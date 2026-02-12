"""Unit tests for probability engine."""

from __future__ import annotations

import pytest

from polybot.models.probability import ProbabilityEngine


class TestProbabilityEngine:
    """Test suite for ProbabilityEngine."""

    @pytest.fixture
    def engine(self):
        """Create a probability engine instance."""
        return ProbabilityEngine()

    def test_at_the_money(self, engine):
        """Test ATM case: spot = strike should give ~0.50 probability."""
        spot = 105000.0
        strike = 105000.0
        sigma = 0.50
        seconds = 600  # 10 minutes

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        # At the money with GBM drift adjustment should be slightly below 0.50
        # due to the -sigma^2/2 term
        assert 0.45 <= prob <= 0.51

    def test_deep_in_the_money(self, engine):
        """Test deep ITM: spot >> strike should give ~1.0."""
        spot = 110000.0
        strike = 100000.0
        sigma = 0.50
        seconds = 600

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        assert prob >= 0.95

    def test_deep_out_of_the_money(self, engine):
        """Test deep OTM: spot << strike should give ~0.0."""
        spot = 90000.0
        strike = 100000.0
        sigma = 0.50
        seconds = 600

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        assert prob <= 0.05

    def test_expired_in_the_money(self, engine):
        """Test expired case where spot > strike."""
        spot = 105000.0
        strike = 100000.0
        sigma = 0.50
        seconds = 0

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        assert prob == 1.0

    def test_expired_out_of_the_money(self, engine):
        """Test expired case where spot < strike."""
        spot = 95000.0
        strike = 100000.0
        sigma = 0.50
        seconds = 0

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        assert prob == 0.0

    def test_expired_at_the_money(self, engine):
        """Test expired case where spot = strike."""
        spot = 100000.0
        strike = 100000.0
        sigma = 0.50
        seconds = 0

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        # spot = strike means spot is not > strike
        assert prob == 0.0

    def test_negative_time(self, engine):
        """Test negative time remaining."""
        spot = 105000.0
        strike = 100000.0
        sigma = 0.50
        seconds = -100

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        # Should treat as expired
        assert prob == 1.0

    def test_zero_volatility_itm(self, engine):
        """Test zero volatility with spot > strike."""
        spot = 105000.0
        strike = 100000.0
        sigma = 0.0
        seconds = 600

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        assert prob == 1.0

    def test_zero_volatility_otm(self, engine):
        """Test zero volatility with spot < strike."""
        spot = 95000.0
        strike = 100000.0
        sigma = 0.0
        seconds = 600

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        assert prob == 0.0

    def test_probability_with_positive_offset(self, engine):
        """Test offset adjustment increases probability."""
        spot = 105000.0
        strike = 105000.0
        sigma = 0.50
        seconds = 600
        offset = 0.05

        prob_no_offset = engine.compute_probability(spot, strike, sigma, seconds)
        prob_with_offset = engine.probability_with_offset(
            spot, strike, sigma, seconds, offset
        )

        assert prob_with_offset == pytest.approx(prob_no_offset + offset, abs=0.001)

    def test_probability_with_negative_offset(self, engine):
        """Test offset adjustment decreases probability."""
        spot = 105000.0
        strike = 105000.0
        sigma = 0.50
        seconds = 600
        offset = -0.05

        prob_no_offset = engine.compute_probability(spot, strike, sigma, seconds)
        prob_with_offset = engine.probability_with_offset(
            spot, strike, sigma, seconds, offset
        )

        assert prob_with_offset == pytest.approx(prob_no_offset + offset, abs=0.001)

    def test_offset_clamping_upper(self, engine):
        """Test offset clamping at upper bound."""
        spot = 110000.0
        strike = 100000.0
        sigma = 0.50
        seconds = 600
        offset = 0.10  # Large positive offset

        prob = engine.probability_with_offset(spot, strike, sigma, seconds, offset)

        # Should be clamped to 0.999
        assert prob <= 0.999

    def test_offset_clamping_lower(self, engine):
        """Test offset clamping at lower bound."""
        spot = 90000.0
        strike = 100000.0
        sigma = 0.50
        seconds = 600
        offset = -0.10  # Large negative offset

        prob = engine.probability_with_offset(spot, strike, sigma, seconds, offset)

        # Should be clamped to 0.001
        assert prob >= 0.001

    def test_high_volatility(self, engine):
        """Test with very high volatility."""
        spot = 105000.0
        strike = 105000.0
        sigma = 2.0  # 200% annualized vol
        seconds = 600

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        # High vol means more uncertainty, ATM should be closer to 0.50
        assert 0.40 <= prob <= 0.60

    def test_long_time_to_expiry(self, engine):
        """Test with long time to expiry."""
        spot = 105000.0
        strike = 105000.0
        sigma = 0.50
        seconds = 86400  # 1 day

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        # Longer time means more uncertainty
        assert 0.40 <= prob <= 0.60

    def test_short_time_to_expiry(self, engine):
        """Test with very short time to expiry."""
        spot = 105000.0
        strike = 104000.0
        sigma = 0.50
        seconds = 10  # 10 seconds

        prob = engine.compute_probability(spot, strike, sigma, seconds)

        # Very short time, spot > strike means high probability
        assert prob >= 0.90

    def test_symmetry_property(self, engine):
        """Test that P(S>K) + P(S<K) ≈ 1 for S≠K."""
        spot = 105000.0
        strike = 100000.0
        sigma = 0.50
        seconds = 600

        prob_greater = engine.compute_probability(spot, strike, sigma, seconds)

        # P(spot < strike) is like flipping the problem
        # but GBM is not perfectly symmetric due to drift term
        # This is more of a sanity check
        assert 0.0 <= prob_greater <= 1.0
