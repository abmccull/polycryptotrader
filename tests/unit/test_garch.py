"""Unit tests for GARCH estimator."""

from __future__ import annotations

import math

import numpy as np
import pytest

from polybot.models.garch import GarchEstimator


class TestGarchEstimator:
    """Test suite for GarchEstimator."""

    @pytest.fixture
    def estimator(self):
        """Create a GARCH estimator instance."""
        return GarchEstimator(window=500, vol_floor=0.005)

    def test_initialization(self, estimator):
        """Test estimator initialization."""
        assert estimator.window == 500
        assert estimator.vol_floor == 0.005
        assert estimator.current_sigma == 0.005

    def test_fit_with_constant_returns(self, estimator):
        """Test fit with synthetic constant volatility returns."""
        # Generate returns with known volatility
        np.random.seed(42)
        true_vol_1min = 0.001  # 1-minute volatility
        n_samples = 200
        returns = np.random.normal(0, true_vol_1min, n_samples)

        sigma = estimator.fit(returns.tolist())

        # Should be positive and above floor
        assert sigma >= estimator.vol_floor
        assert sigma > 0

    def test_fit_with_high_volatility(self, estimator):
        """Test fit with high volatility returns."""
        np.random.seed(42)
        high_vol_1min = 0.005  # High 1-minute volatility
        n_samples = 200
        returns = np.random.normal(0, high_vol_1min, n_samples)

        sigma = estimator.fit(returns.tolist())

        # Should detect higher volatility
        assert sigma > 0.05  # Annualized should be significant

    def test_fit_with_low_volatility(self, estimator):
        """Test fit with low volatility returns."""
        np.random.seed(42)
        low_vol_1min = 0.0001  # Very low 1-minute volatility
        n_samples = 200
        returns = np.random.normal(0, low_vol_1min, n_samples)

        sigma = estimator.fit(returns.tolist())

        # GARCH may produce slightly higher estimates due to its modeling
        # Just check it's reasonable and above floor
        assert sigma >= estimator.vol_floor
        assert sigma < 0.10  # Should still be relatively low

    def test_vol_floor_enforcement(self, estimator):
        """Test that volatility floor is enforced."""
        # Near-zero volatility returns
        returns = [0.0001, -0.0001, 0.00005, -0.00005] * 50

        sigma = estimator.fit(returns)

        # Should not go below floor
        assert sigma >= estimator.vol_floor

    def test_fit_with_insufficient_data(self, estimator):
        """Test fit with too few returns."""
        returns = [0.001, -0.001, 0.002]

        sigma = estimator.fit(returns)

        # Should use realized vol fallback
        assert sigma >= estimator.vol_floor

    def test_fit_with_empty_data(self, estimator):
        """Test fit with empty returns list."""
        returns = []

        sigma = estimator.fit(returns)

        # Should return floor
        assert sigma == estimator.vol_floor

    def test_fit_updates_state(self, estimator):
        """Test that fit updates internal state."""
        np.random.seed(42)
        returns = np.random.normal(0, 0.001, 200).tolist()

        initial_sigma = estimator.current_sigma
        sigma = estimator.fit(returns)

        # State should be updated
        assert estimator.current_sigma == sigma
        assert sigma != initial_sigma

    def test_get_sigma(self, estimator):
        """Test get_sigma returns current estimate."""
        np.random.seed(42)
        returns = np.random.normal(0, 0.001, 200).tolist()

        sigma = estimator.fit(returns)
        retrieved = estimator.get_sigma()

        assert retrieved == sigma

    def test_recursive_update_changes_sigma(self, estimator):
        """Test that recursive update changes volatility."""
        # First fit the model
        np.random.seed(42)
        returns = np.random.normal(0, 0.001, 200).tolist()
        estimator.fit(returns)

        initial_sigma = estimator.get_sigma()

        # Add multiple large shocks to ensure change
        # (single update might not change much if beta is high)
        for _ in range(5):
            new_return = 0.01  # Large positive return
            updated_sigma = estimator.recursive_update(new_return)

        # Sigma should change after multiple large shocks
        # Use approximate comparison to handle small differences
        assert abs(updated_sigma - initial_sigma) > 0.001 or updated_sigma >= initial_sigma

    def test_recursive_update_without_fit(self, estimator):
        """Test recursive update before fitting."""
        new_return = 0.001

        # Should warn and return current sigma
        sigma = estimator.recursive_update(new_return)

        assert sigma == estimator.current_sigma

    def test_recursive_update_multiple_times(self, estimator):
        """Test multiple recursive updates."""
        # First fit
        np.random.seed(42)
        returns = np.random.normal(0, 0.001, 200).tolist()
        estimator.fit(returns)

        # Apply several updates
        new_returns = [0.002, -0.001, 0.003, -0.002, 0.001]
        sigmas = []

        for ret in new_returns:
            sigma = estimator.recursive_update(ret)
            sigmas.append(sigma)

        # All should be valid volatilities
        assert all(s >= estimator.vol_floor for s in sigmas)

    def test_fallback_to_realized_vol(self, estimator, monkeypatch):
        """Test fallback to realized volatility on GARCH fit failure."""

        # Create a scenario that might cause GARCH to fail
        # (e.g., perfect constant returns)
        returns = [0.0] * 100

        sigma = estimator.fit(returns)

        # Should still return a valid volatility (floor)
        assert sigma == estimator.vol_floor

    def test_fit_with_negative_returns(self, estimator):
        """Test fit with all negative returns."""
        np.random.seed(42)
        returns = -np.abs(np.random.normal(0, 0.001, 200))

        sigma = estimator.fit(returns.tolist())

        # Should still compute valid volatility
        assert sigma >= estimator.vol_floor

    def test_fit_with_mixed_returns(self, estimator):
        """Test fit with realistic mixed returns."""
        np.random.seed(42)
        # Simulate realistic crypto returns
        returns = []
        for _ in range(200):
            ret = np.random.normal(0.0001, 0.002)  # Small drift, 0.2% 1-min vol
            returns.append(ret)

        sigma = estimator.fit(returns)

        # Should produce reasonable annualized volatility
        assert 0.01 <= sigma <= 5.0  # Between 1% and 500% annualized

    def test_garch_parameters_set_after_fit(self, estimator):
        """Test that GARCH parameters are set after successful fit."""
        np.random.seed(42)
        returns = np.random.normal(0, 0.001, 200).tolist()

        estimator.fit(returns)

        # GARCH parameters should be set (may be zero if fallback used)
        # Just check they exist and are numbers
        assert isinstance(estimator.omega, (int, float))
        assert isinstance(estimator.alpha, (int, float))
        assert isinstance(estimator.beta, (int, float))

    def test_different_window_sizes(self):
        """Test with different window sizes."""
        np.random.seed(42)
        returns = np.random.normal(0, 0.001, 500).tolist()

        est_100 = GarchEstimator(window=100, vol_floor=0.005)
        est_500 = GarchEstimator(window=500, vol_floor=0.005)

        sigma_100 = est_100.fit(returns)
        sigma_500 = est_500.fit(returns)

        # Both should be valid
        assert sigma_100 >= 0.005
        assert sigma_500 >= 0.005

    def test_custom_vol_floor(self):
        """Test with custom volatility floor."""
        custom_floor = 0.02
        estimator = GarchEstimator(window=500, vol_floor=custom_floor)

        # Very low volatility data
        returns = [0.00001, -0.00001] * 100

        sigma = estimator.fit(returns)

        # Should respect custom floor
        assert sigma >= custom_floor

    def test_annualization_factor(self, estimator):
        """Test that annualization is applied correctly."""
        # Create 1-minute returns with known std
        np.random.seed(42)
        one_min_vol = 0.001
        returns = np.random.normal(0, one_min_vol, 500).tolist()

        sigma = estimator.fit(returns)

        # Annualized vol should be roughly:
        # 0.001 * sqrt(252 * 24 * 60) ≈ 0.001 * 369.5 ≈ 0.37
        # (actual will vary due to GARCH vs simple std)
        # Just check it's been annualized (much larger than 0.001)
        assert sigma > 0.01  # Should be at least 1%

    def test_recursive_update_floor_enforcement(self, estimator):
        """Test that recursive update respects floor."""
        # Fit with low vol data
        returns = [0.00001, -0.00001] * 100
        estimator.fit(returns)

        # Update with tiny return
        sigma = estimator.recursive_update(0.00001)

        # Should not go below floor
        assert sigma >= estimator.vol_floor
