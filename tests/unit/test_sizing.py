"""Unit tests for position sizing functions."""

from __future__ import annotations

import pytest

from polybot.strategy.base import BookSnapshot
from polybot.strategy.sizing import (
    calculate_visible_depth,
    clamp_size,
    compute_kelly_size,
)


class TestComputeKellySize:
    """Tests for compute_kelly_size function."""

    def test_kelly_with_edge(self) -> None:
        """Test Kelly sizing with positive edge."""
        # pi_true = 0.60, price = 0.40, fee = 0.0625
        # effective_price = 0.4625
        # b = (1 - 0.4625) / 0.4625 = 1.162
        # f* = (0.60 * 1.162 - 0.40) / 1.162 = 0.253
        # f_adjusted = 0.253 * 0.25 = 0.0632
        # size = 0.0632 * 100 = 6.32

        size = compute_kelly_size(
            pi_true=0.60,
            market_price=0.40,
            fee_rate=0.0625,
            bankroll=100.0,
            kelly_fraction=0.25,
        )

        assert size > 0.0
        assert size < 10.0  # Quarter-Kelly should be conservative

    def test_kelly_no_edge(self) -> None:
        """Test Kelly returns 0 when no edge."""
        # pi_true = 0.50, price = 0.50, fee = 0.0625
        # effective_price = 0.5625
        # No edge, should return 0

        size = compute_kelly_size(
            pi_true=0.50,
            market_price=0.50,
            fee_rate=0.0625,
            bankroll=100.0,
            kelly_fraction=0.25,
        )

        assert size == 0.0

    def test_kelly_negative_edge(self) -> None:
        """Test Kelly returns 0 when negative edge."""
        # pi_true = 0.40, price = 0.60, fee = 0.0625
        # Negative edge, should return 0

        size = compute_kelly_size(
            pi_true=0.40,
            market_price=0.60,
            fee_rate=0.0625,
            bankroll=100.0,
            kelly_fraction=0.25,
        )

        assert size == 0.0

    def test_kelly_high_probability(self) -> None:
        """Test Kelly with high model probability."""
        # pi_true = 0.80, price = 0.50
        # Strong edge, should size larger

        size = compute_kelly_size(
            pi_true=0.80,
            market_price=0.50,
            fee_rate=0.0625,
            bankroll=100.0,
            kelly_fraction=0.25,
        )

        assert size > 10.0  # Should be significant with strong edge

    def test_kelly_invalid_probability(self) -> None:
        """Test Kelly handles invalid probabilities."""
        # pi_true = 1.5 (invalid)
        size = compute_kelly_size(
            pi_true=1.5,
            market_price=0.50,
            fee_rate=0.0625,
            bankroll=100.0,
            kelly_fraction=0.25,
        )

        assert size == 0.0

        # pi_true = -0.1 (invalid)
        size = compute_kelly_size(
            pi_true=-0.1,
            market_price=0.50,
            fee_rate=0.0625,
            bankroll=100.0,
            kelly_fraction=0.25,
        )

        assert size == 0.0

    def test_kelly_invalid_price(self) -> None:
        """Test Kelly handles invalid prices."""
        # price = 1.0 (no room for profit after fees)
        size = compute_kelly_size(
            pi_true=0.60,
            market_price=1.0,
            fee_rate=0.0625,
            bankroll=100.0,
            kelly_fraction=0.25,
        )

        assert size == 0.0

    def test_kelly_full_vs_quarter(self) -> None:
        """Test that quarter-Kelly is 1/4 of full Kelly."""
        full_kelly = compute_kelly_size(
            pi_true=0.65,
            market_price=0.45,
            fee_rate=0.05,
            bankroll=100.0,
            kelly_fraction=1.0,
        )

        quarter_kelly = compute_kelly_size(
            pi_true=0.65,
            market_price=0.45,
            fee_rate=0.05,
            bankroll=100.0,
            kelly_fraction=0.25,
        )

        assert quarter_kelly == pytest.approx(full_kelly / 4.0, rel=0.01)


class TestClampSize:
    """Tests for clamp_size function."""

    def test_clamp_within_bounds(self) -> None:
        """Test that size within bounds is unchanged."""
        size = clamp_size(
            size=50.0,
            min_bet=5.0,
            max_bet=200.0,
            visible_depth=1000.0,
            liquidity_cap=0.60,
        )

        assert size == 50.0

    def test_clamp_below_minimum(self) -> None:
        """Test that size below minimum returns 0."""
        size = clamp_size(
            size=3.0,
            min_bet=5.0,
            max_bet=200.0,
            visible_depth=1000.0,
            liquidity_cap=0.60,
        )

        assert size == 0.0

    def test_clamp_above_maximum(self) -> None:
        """Test that size above maximum is clamped."""
        size = clamp_size(
            size=250.0,
            min_bet=5.0,
            max_bet=200.0,
            visible_depth=1000.0,
            liquidity_cap=0.60,
        )

        assert size == 200.0

    def test_clamp_liquidity_cap(self) -> None:
        """Test that size respects liquidity cap."""
        # visible_depth = 100, cap = 0.60 -> max = 60
        size = clamp_size(
            size=80.0,
            min_bet=5.0,
            max_bet=200.0,
            visible_depth=100.0,
            liquidity_cap=0.60,
        )

        assert size == 60.0

    def test_clamp_liquidity_below_minimum(self) -> None:
        """Test that liquidity cap can result in 0 if below minimum."""
        # visible_depth = 5, cap = 0.60 -> max = 3
        # 3 < min_bet of 5, so should return 0
        size = clamp_size(
            size=50.0,
            min_bet=5.0,
            max_bet=200.0,
            visible_depth=5.0,
            liquidity_cap=0.60,
        )

        assert size == 0.0

    def test_clamp_zero_size(self) -> None:
        """Test that zero size returns zero."""
        size = clamp_size(
            size=0.0,
            min_bet=5.0,
            max_bet=200.0,
            visible_depth=1000.0,
            liquidity_cap=0.60,
        )

        assert size == 0.0

    def test_clamp_negative_size(self) -> None:
        """Test that negative size returns zero."""
        size = clamp_size(
            size=-10.0,
            min_bet=5.0,
            max_bet=200.0,
            visible_depth=1000.0,
            liquidity_cap=0.60,
        )

        assert size == 0.0

    def test_clamp_all_bounds(self) -> None:
        """Test with size that hits multiple constraints."""
        # Size is large, but both max_bet and liquidity_cap apply
        # max_bet = 50, liquidity_cap * depth = 0.60 * 60 = 36
        # Should clamp to 36 (more restrictive)
        size = clamp_size(
            size=100.0,
            min_bet=5.0,
            max_bet=50.0,
            visible_depth=60.0,
            liquidity_cap=0.60,
        )

        assert size == 36.0


def _book(bids: list[tuple[float, float]], asks: list[tuple[float, float]]) -> BookSnapshot:
    best_bid = bids[0][0] if bids else 0.0
    best_ask = asks[0][0] if asks else 1.0
    return BookSnapshot(
        bids=bids,
        asks=asks,
        best_bid=best_bid,
        best_ask=best_ask,
        timestamp=0.0,
    )


class TestCalculateVisibleDepth:
    """Tests for calculate_visible_depth function."""

    def test_depth_buy_side(self) -> None:
        """Test depth calculation for buy orders (uses asks)."""
        book = _book(
            bids=[(0.45, 100), (0.44, 200)],
            asks=[(0.50, 100), (0.51, 150)],  # 50 + 76.5 = 126.5
        )

        depth = calculate_visible_depth(book, "BUY_YES")

        assert depth == pytest.approx(126.5, rel=0.01)

    def test_depth_sell_side(self) -> None:
        """Test depth calculation for sell orders (uses bids)."""
        book = _book(
            bids=[(0.45, 100), (0.44, 200)],  # 45 + 88 = 133
            asks=[(0.50, 100), (0.51, 150)],
        )

        depth = calculate_visible_depth(book, "SELL")

        assert depth == pytest.approx(133.0, rel=0.01)

    def test_depth_empty_book(self) -> None:
        """Test depth with empty order book."""
        book = _book(bids=[], asks=[])

        depth = calculate_visible_depth(book, "BUY_YES")

        assert depth == 0.0

    def test_depth_single_level(self) -> None:
        """Test depth with single order book level."""
        book = _book(
            bids=[(0.45, 100)],
            asks=[(0.50, 50)],  # 0.50 * 50 = 25
        )

        depth = calculate_visible_depth(book, "BUY_NO")

        assert depth == 25.0
