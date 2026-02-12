"""GARCH(1,1) volatility estimator with recursive updates."""

from __future__ import annotations

import math

import numpy as np
from arch import arch_model

from polybot.utils.logging import get_logger

logger = get_logger(__name__)

# Annualization factor for 1-minute returns
# 252 trading days * 24 hours * 60 minutes
ANNUALIZATION_FACTOR = math.sqrt(252 * 24 * 60)


class GarchEstimator:
    """
    GARCH(1,1) volatility estimator with fallback to realized volatility.

    Uses the arch library for full GARCH fitting and maintains state for
    recursive updates between refits.
    """

    def __init__(self, window: int = 500, vol_floor: float = 0.005):
        """
        Initialize GARCH estimator.

        Args:
            window: Number of returns to use for fitting
            vol_floor: Minimum volatility (annualized)
        """
        self.window = window
        self.vol_floor = vol_floor

        # GARCH(1,1) parameters: h_t = omega + alpha * e_{t-1}^2 + beta * h_{t-1}
        self.omega: float = 0.0
        self.alpha: float = 0.0
        self.beta: float = 0.0

        # Current state
        self.current_sigma: float = vol_floor
        self.last_variance: float = (vol_floor / ANNUALIZATION_FACTOR) ** 2
        self.last_return: float = 0.0

        logger.info(
            "garch_estimator_initialized",
            window=window,
            vol_floor=vol_floor,
        )

    def fit(self, returns: list[float]) -> float:
        """
        Fit GARCH(1,1) model to returns and return annualized volatility.

        Args:
            returns: List of percentage returns (e.g., 0.001 for 0.1% return)

        Returns:
            Annualized volatility (sigma)
        """
        if len(returns) < 10:
            logger.warning(
                "garch_fit_insufficient_data",
                n_returns=len(returns),
                required_min=10,
            )
            # Fallback to realized vol
            return self._realized_vol(returns)

        try:
            # Convert to numpy array and scale to percentage points
            returns_array = np.array(returns[-self.window :]) * 100

            # Fit GARCH(1,1)
            model = arch_model(
                returns_array,
                vol="GARCH",
                p=1,
                q=1,
                rescale=False,
            )

            result = model.fit(disp="off", show_warning=False)

            # Extract parameters
            self.omega = result.params["omega"]
            self.alpha = result.params["alpha[1]"]
            self.beta = result.params["beta[1]"]

            # Get forecast variance (1-step ahead)
            forecast = result.forecast(horizon=1)
            forecast_variance = forecast.variance.iloc[-1, 0]

            # Convert variance to volatility (annualized)
            # forecast_variance is in (percentage points)^2
            # Convert back to decimal and annualize
            sigma = math.sqrt(forecast_variance) / 100 * ANNUALIZATION_FACTOR

            # Apply floor
            sigma = max(sigma, self.vol_floor)

            # Update state
            self.current_sigma = sigma
            # Store variance in percentage points^2 for recursive updates
            self.last_variance = forecast_variance
            if len(returns) > 0:
                self.last_return = returns[-1]

            logger.info(
                "garch_fit_success",
                n_returns=len(returns),
                omega=self.omega,
                alpha=self.alpha,
                beta=self.beta,
                forecast_variance=forecast_variance,
                sigma=sigma,
            )

            return sigma

        except Exception as e:
            logger.error(
                "garch_fit_failed",
                error=str(e),
                error_type=type(e).__name__,
                n_returns=len(returns),
            )
            # Fallback to realized volatility
            return self._realized_vol(returns)

    def recursive_update(self, new_return: float) -> float:
        """
        Fast recursive update using GARCH equation between full refits.

        Uses: h_t = omega + alpha * e_{t-1}^2 + beta * h_{t-1}

        Args:
            new_return: New return observation (decimal, e.g., 0.001 for 0.1%)

        Returns:
            Updated annualized volatility
        """
        if self.alpha == 0 and self.beta == 0:
            # GARCH not yet fitted, cannot do recursive update
            logger.warning("garch_recursive_update_without_fit")
            self.last_return = new_return
            return self.current_sigma

        # Compute new variance using GARCH(1,1) recursion
        # Convert return to percentage points
        epsilon_t_minus_1 = self.last_return * 100

        # h_t = omega + alpha * e_{t-1}^2 + beta * h_{t-1}
        # Note: omega, alpha, beta are from arch library and work in percentage points^2
        # last_variance is stored in percentage points^2
        new_variance = self.omega + self.alpha * (epsilon_t_minus_1**2) + self.beta * self.last_variance

        # Convert variance to annualized sigma
        # new_variance is in (percentage points)^2
        sigma = math.sqrt(new_variance) / 100 * ANNUALIZATION_FACTOR

        # Apply floor
        sigma = max(sigma, self.vol_floor)

        # Update state
        self.last_variance = new_variance
        self.last_return = new_return
        self.current_sigma = sigma

        logger.debug(
            "garch_recursive_update",
            new_return=new_return,
            new_variance=new_variance,
            sigma=sigma,
        )

        return sigma

    def get_sigma(self) -> float:
        """
        Get current volatility estimate.

        Returns:
            Current annualized volatility
        """
        return self.current_sigma

    def _realized_vol(self, returns: list[float]) -> float:
        """
        Fallback: compute realized volatility from returns.

        Args:
            returns: List of returns

        Returns:
            Annualized realized volatility
        """
        if len(returns) < 2:
            logger.warning("realized_vol_insufficient_data", n_returns=len(returns))
            return self.vol_floor

        returns_array = np.array(returns)
        std: float = float(np.std(returns_array, ddof=1))
        sigma = std * ANNUALIZATION_FACTOR

        # Apply floor
        sigma = max(sigma, self.vol_floor)

        # Update current sigma
        self.current_sigma = sigma

        logger.info(
            "realized_vol_computed",
            n_returns=len(returns),
            std=std,
            sigma=sigma,
        )

        return sigma
