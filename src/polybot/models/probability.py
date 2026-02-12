"""GBM probability engine for binary outcome markets."""

from __future__ import annotations

import math

from scipy.stats import norm  # type: ignore[import-untyped]

from polybot.utils.logging import get_logger

logger = get_logger(__name__)

SECONDS_PER_YEAR = 365.25 * 24 * 3600


class ProbabilityEngine:
    """
    Computes risk-neutral probability of S > K at expiry using Geometric Brownian Motion.

    Formula: pi = N((ln(S/K) - (sigma^2/2)*tau) / (sigma*sqrt(tau)))
    where N is the standard normal CDF.
    """

    def compute_probability(
        self,
        spot: float,
        strike: float,
        sigma: float,
        seconds_remaining: float,
    ) -> float:
        """
        Compute the probability that spot > strike at expiry.

        Args:
            spot: Current spot price
            strike: Strike price
            sigma: Annualized volatility (e.g., 0.50 for 50%)
            seconds_remaining: Time to expiry in seconds

        Returns:
            Probability in [0, 1]
        """
        # Handle expired case
        if seconds_remaining <= 0:
            return 1.0 if spot > strike else 0.0

        # Handle zero or negative volatility
        if sigma <= 0:
            return 1.0 if spot > strike else 0.0

        # Convert seconds to years
        tau = seconds_remaining / SECONDS_PER_YEAR

        # Handle edge cases
        if tau <= 0:
            return 1.0 if spot > strike else 0.0

        # Compute d parameter
        try:
            ln_ratio = math.log(spot / strike)
            drift_adjustment = (sigma**2 / 2) * tau
            numerator = ln_ratio - drift_adjustment
            denominator = sigma * math.sqrt(tau)

            d = numerator / denominator

            # Compute probability using standard normal CDF
            probability: float = float(norm.cdf(d))

            logger.debug(
                "probability_computed",
                spot=spot,
                strike=strike,
                sigma=sigma,
                seconds_remaining=seconds_remaining,
                tau=tau,
                d=d,
                probability=probability,
            )

            return probability

        except (ValueError, ZeroDivisionError) as e:
            logger.warning(
                "probability_computation_error",
                error=str(e),
                spot=spot,
                strike=strike,
                sigma=sigma,
                seconds_remaining=seconds_remaining,
            )
            # Fallback to deterministic
            return 1.0 if spot > strike else 0.0

    def probability_with_offset(
        self,
        spot: float,
        strike: float,
        sigma: float,
        seconds_remaining: float,
        offset: float = 0.0,
    ) -> float:
        """
        Compute probability with calibration offset applied.

        Args:
            spot: Current spot price
            strike: Strike price
            sigma: Annualized volatility
            seconds_remaining: Time to expiry in seconds
            offset: Calibration adjustment (e.g., +0.05 to increase probability by 5%)

        Returns:
            Adjusted probability clamped to [0.001, 0.999]
        """
        raw_prob = self.compute_probability(spot, strike, sigma, seconds_remaining)
        adjusted = raw_prob + offset

        # Clamp to valid range
        clamped = max(0.001, min(0.999, adjusted))

        logger.debug(
            "probability_with_offset",
            raw_prob=raw_prob,
            offset=offset,
            adjusted=adjusted,
            clamped=clamped,
        )

        return clamped
