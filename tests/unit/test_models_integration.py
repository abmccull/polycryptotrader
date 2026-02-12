"""Integration test to verify all Phase 3 models work together."""

from __future__ import annotations

import numpy as np
import pytest

from polybot.config import load_settings
from polybot.models.calibration import CalibrationTracker
from polybot.models.fee_calculator import FeeCalculator
from polybot.models.garch import GarchEstimator
from polybot.models.microstructure import MicrostructureAnalyzer
from polybot.models.probability import ProbabilityEngine


class TestModelsIntegration:
    """Test that all Phase 3 models can be instantiated and used together."""

    @pytest.fixture
    def settings(self):
        """Load settings."""
        return load_settings()

    def test_end_to_end_scenario(self, settings):
        """
        Test a realistic end-to-end scenario using all models.

        Scenario: BTC is at $105,000. There's a market for "BTC > $106,000 at 12:15 PM".
        10 minutes remaining. We want to evaluate if we should buy.
        """
        # Initialize models
        prob_engine = ProbabilityEngine()
        fee_calc = FeeCalculator(
            fee_rate=settings.fees.fee_rate,
            maker_rebate_rate=settings.fees.maker_rebate_rate,
        )
        garch = GarchEstimator(
            window=settings.volatility.garch_window,
            vol_floor=settings.volatility.vol_floor,
        )
        microstructure = MicrostructureAnalyzer()
        calibration = CalibrationTracker()

        # Market data
        spot_price = 105000.0
        strike = 106000.0
        seconds_remaining = 600  # 10 minutes

        # Generate synthetic price history (1-minute returns)
        np.random.seed(42)
        returns = np.random.normal(0, 0.002, 200).tolist()  # ~0.2% 1-min vol

        # Fit GARCH to get volatility estimate
        sigma = garch.fit(returns)
        assert sigma > 0
        print(f"Annualized volatility: {sigma:.2%}")

        # Compute probability
        prob = prob_engine.compute_probability(spot_price, strike, sigma, seconds_remaining)
        assert 0.0 <= prob <= 1.0
        print(f"Probability of BTC > {strike}: {prob:.2%}")

        # Order book data
        bids = [(0.48, 500.0), (0.47, 300.0), (0.46, 200.0)]
        asks = [(0.50, 400.0), (0.51, 350.0), (0.52, 250.0)]

        # Market microstructure analysis
        mid = microstructure.mid_price(bids, asks)
        half_spread = microstructure.half_spread(bids, asks)
        imbalance = microstructure.book_imbalance(bids, asks, depth=3)

        print(f"Mid price: {mid:.3f}")
        print(f"Half spread: {half_spread:.4f}")
        print(f"Book imbalance: {imbalance:.2f}")

        # Calculate expected value
        market_price = asks[0][0]  # Best ask
        net_ev = fee_calc.net_ev(prob, market_price)

        print(f"Market price: {market_price:.3f}")
        print(f"Net EV: {net_ev:.4f}")

        # Check if trade is profitable
        is_profitable = net_ev > 0
        print(f"Should trade: {is_profitable}")

        # Record prediction for calibration (simulate outcome)
        outcome = spot_price > strike  # Assume current price determines outcome
        calibration.record(prob, outcome)

        # Verify calibration
        stats = calibration.get_stats()
        assert stats["count"] == 1
        print(f"Calibration stats: {stats}")

    def test_all_models_can_be_initialized(self, settings):
        """Test that all models can be initialized with settings."""
        prob_engine = ProbabilityEngine()
        assert prob_engine is not None

        fee_calc = FeeCalculator(
            fee_rate=settings.fees.fee_rate,
            maker_rebate_rate=settings.fees.maker_rebate_rate,
        )
        assert fee_calc.fee_rate == settings.fees.fee_rate

        garch = GarchEstimator(
            window=settings.volatility.garch_window,
            vol_floor=settings.volatility.vol_floor,
        )
        assert garch.window == settings.volatility.garch_window
        assert garch.vol_floor == settings.volatility.vol_floor

        microstructure = MicrostructureAnalyzer()
        assert microstructure is not None

        calibration = CalibrationTracker()
        assert len(calibration.predictions) == 0

    def test_probability_with_garch_volatility(self, settings):
        """Test probability computation with GARCH-estimated volatility."""
        prob_engine = ProbabilityEngine()
        garch = GarchEstimator(vol_floor=settings.volatility.vol_floor)

        # Generate returns and fit GARCH
        np.random.seed(42)
        returns = np.random.normal(0, 0.001, 200).tolist()
        sigma = garch.fit(returns)

        # Compute probability
        prob = prob_engine.compute_probability(
            spot=105000.0,
            strike=105000.0,
            sigma=sigma,
            seconds_remaining=900,
        )

        # Should be close to 0.5 for ATM
        assert 0.4 <= prob <= 0.6

    def test_fee_adjusted_edge_calculation(self, settings):
        """Test calculating edge after fees."""
        prob_engine = ProbabilityEngine()
        fee_calc = FeeCalculator(
            fee_rate=settings.fees.fee_rate,
            maker_rebate_rate=settings.fees.maker_rebate_rate,
        )

        # Simple case: 60% true prob, 50% market price
        true_prob = 0.60
        market_price = 0.50
        sigma = 0.50

        # Calculate net EV
        net_ev = fee_calc.net_ev(true_prob, market_price)

        # Should be positive (good trade)
        assert net_ev > 0

        # Breakeven edge
        breakeven = fee_calc.breakeven_edge(market_price)
        raw_edge = true_prob - market_price

        # Raw edge should exceed breakeven
        assert raw_edge > breakeven
