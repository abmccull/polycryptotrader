"""Unit tests for microstructure analyzer."""

from __future__ import annotations

import pytest

from polybot.models.microstructure import MicrostructureAnalyzer


class TestMicrostructureAnalyzer:
    """Test suite for MicrostructureAnalyzer."""

    @pytest.fixture
    def analyzer(self):
        """Create a microstructure analyzer instance."""
        return MicrostructureAnalyzer()

    @pytest.fixture
    def sample_book(self):
        """Create a sample order book."""
        bids = [
            (0.50, 100.0),
            (0.49, 200.0),
            (0.48, 150.0),
            (0.47, 100.0),
            (0.46, 50.0),
        ]
        asks = [
            (0.52, 100.0),
            (0.53, 200.0),
            (0.54, 150.0),
            (0.55, 100.0),
            (0.56, 50.0),
        ]
        return bids, asks

    def test_half_spread(self, analyzer, sample_book):
        """Test half spread calculation."""
        bids, asks = sample_book

        spread = analyzer.half_spread(bids, asks)

        # (0.52 - 0.50) / 2 = 0.01
        assert spread == pytest.approx(0.01)

    def test_half_spread_tight_book(self, analyzer):
        """Test half spread with tight market."""
        bids = [(0.505, 100.0)]
        asks = [(0.506, 100.0)]

        spread = analyzer.half_spread(bids, asks)

        assert spread == pytest.approx(0.0005)

    def test_half_spread_wide_book(self, analyzer):
        """Test half spread with wide market."""
        bids = [(0.40, 100.0)]
        asks = [(0.60, 100.0)]

        spread = analyzer.half_spread(bids, asks)

        assert spread == pytest.approx(0.10)

    def test_half_spread_empty_bids(self, analyzer):
        """Test half spread with empty bids."""
        bids: list[tuple[float, float]] = []
        asks = [(0.52, 100.0)]

        spread = analyzer.half_spread(bids, asks)

        assert spread == 0.0

    def test_half_spread_empty_asks(self, analyzer):
        """Test half spread with empty asks."""
        bids = [(0.50, 100.0)]
        asks: list[tuple[float, float]] = []

        spread = analyzer.half_spread(bids, asks)

        assert spread == 0.0

    def test_mid_price(self, analyzer, sample_book):
        """Test mid price calculation."""
        bids, asks = sample_book

        mid = analyzer.mid_price(bids, asks)

        # (0.50 + 0.52) / 2 = 0.51
        assert mid == pytest.approx(0.51)

    def test_mid_price_empty_book(self, analyzer):
        """Test mid price with empty book."""
        mid = analyzer.mid_price([], [])
        assert mid == 0.0

    def test_book_imbalance_balanced(self, analyzer):
        """Test book imbalance with balanced book."""
        bids = [(0.50, 100.0)] * 5
        asks = [(0.52, 100.0)] * 5

        imbalance = analyzer.book_imbalance(bids, asks, depth=5)

        # Equal volume on both sides
        assert imbalance == pytest.approx(0.0)

    def test_book_imbalance_buy_pressure(self, analyzer):
        """Test book imbalance with buy pressure."""
        bids = [(0.50, 200.0)] * 5
        asks = [(0.52, 100.0)] * 5

        imbalance = analyzer.book_imbalance(bids, asks, depth=5)

        # More volume on bid side
        # (1000 - 500) / (1000 + 500) = 500 / 1500 = 0.333...
        assert imbalance == pytest.approx(0.333, abs=0.01)

    def test_book_imbalance_sell_pressure(self, analyzer):
        """Test book imbalance with sell pressure."""
        bids = [(0.50, 100.0)] * 5
        asks = [(0.52, 300.0)] * 5

        imbalance = analyzer.book_imbalance(bids, asks, depth=5)

        # More volume on ask side
        # (500 - 1500) / (500 + 1500) = -1000 / 2000 = -0.5
        assert imbalance == pytest.approx(-0.5)

    def test_book_imbalance_all_bids(self, analyzer):
        """Test book imbalance with no asks."""
        bids = [(0.50, 100.0)] * 5
        asks: list[tuple[float, float]] = []

        imbalance = analyzer.book_imbalance(bids, asks, depth=5)

        # All volume on bid side
        assert imbalance == pytest.approx(1.0)

    def test_book_imbalance_all_asks(self, analyzer):
        """Test book imbalance with no bids."""
        bids: list[tuple[float, float]] = []
        asks = [(0.52, 100.0)] * 5

        imbalance = analyzer.book_imbalance(bids, asks, depth=5)

        # All volume on ask side
        assert imbalance == pytest.approx(-1.0)

    def test_book_imbalance_no_volume(self, analyzer):
        """Test book imbalance with no volume."""
        bids: list[tuple[float, float]] = []
        asks: list[tuple[float, float]] = []

        imbalance = analyzer.book_imbalance(bids, asks, depth=5)

        assert imbalance == 0.0

    def test_book_imbalance_limited_depth(self, analyzer, sample_book):
        """Test book imbalance with limited depth."""
        bids, asks = sample_book

        # Only top 2 levels
        imbalance = analyzer.book_imbalance(bids, asks, depth=2)

        # bids: 100 + 200 = 300
        # asks: 100 + 200 = 300
        assert imbalance == pytest.approx(0.0)

    def test_market_impact_single_level(self, analyzer):
        """Test market impact with single level fill."""
        asks = [(0.52, 100.0), (0.53, 200.0)]

        avg_price = analyzer.market_impact(50.0, asks)

        # Fill 50 shares at 0.52
        assert avg_price == pytest.approx(0.52)

    def test_market_impact_multiple_levels(self, analyzer):
        """Test market impact across multiple levels."""
        asks = [(0.52, 100.0), (0.53, 100.0), (0.54, 100.0)]

        avg_price = analyzer.market_impact(150.0, asks)

        # Fill 100 at 0.52, 50 at 0.53
        # Cost = 100*0.52 + 50*0.53 = 52 + 26.5 = 78.5
        # Avg = 78.5 / 150 = 0.523333...
        assert avg_price == pytest.approx(0.5233, abs=0.001)

    def test_market_impact_insufficient_liquidity(self, analyzer):
        """Test market impact with insufficient liquidity."""
        asks = [(0.52, 50.0)]

        avg_price = analyzer.market_impact(100.0, asks)

        # Not enough liquidity
        assert avg_price == 0.0

    def test_market_impact_exact_fill(self, analyzer):
        """Test market impact with exact book depth."""
        asks = [(0.52, 100.0), (0.53, 50.0)]

        avg_price = analyzer.market_impact(150.0, asks)

        # Fill exactly all available
        # Cost = 100*0.52 + 50*0.53 = 52 + 26.5 = 78.5
        expected = 78.5 / 150.0
        assert avg_price == pytest.approx(expected)

    def test_market_impact_zero_size(self, analyzer):
        """Test market impact with zero size."""
        asks = [(0.52, 100.0)]

        avg_price = analyzer.market_impact(0.0, asks)

        assert avg_price == 0.0

    def test_market_impact_empty_book(self, analyzer):
        """Test market impact with empty book."""
        asks: list[tuple[float, float]] = []

        avg_price = analyzer.market_impact(100.0, asks)

        assert avg_price == 0.0

    def test_effective_price(self, analyzer):
        """Test that effective_price aliases market_impact."""
        asks = [(0.52, 100.0), (0.53, 100.0)]

        impact_price = analyzer.market_impact(50.0, asks)
        effective = analyzer.effective_price(50.0, asks)

        assert effective == impact_price

    def test_visible_depth_full(self, analyzer, sample_book):
        """Test visible depth calculation."""
        bids, asks = sample_book

        depth = analyzer.visible_depth(bids, levels=5)

        # 0.50*100 + 0.49*200 + 0.48*150 + 0.47*100 + 0.46*50
        # = 50 + 98 + 72 + 47 + 23 = 290
        expected = (
            0.50 * 100
            + 0.49 * 200
            + 0.48 * 150
            + 0.47 * 100
            + 0.46 * 50
        )
        assert depth == pytest.approx(expected)

    def test_visible_depth_limited_levels(self, analyzer, sample_book):
        """Test visible depth with limited levels."""
        bids, asks = sample_book

        depth = analyzer.visible_depth(bids, levels=2)

        # Only top 2 levels
        # 0.50*100 + 0.49*200 = 50 + 98 = 148
        expected = 0.50 * 100 + 0.49 * 200
        assert depth == pytest.approx(expected)

    def test_visible_depth_empty_book(self, analyzer):
        """Test visible depth with empty book."""
        depth = analyzer.visible_depth([], levels=10)
        assert depth == 0.0

    def test_visible_depth_asks(self, analyzer, sample_book):
        """Test visible depth on ask side."""
        bids, asks = sample_book

        depth = analyzer.visible_depth(asks, levels=3)

        # 0.52*100 + 0.53*200 + 0.54*150 = 52 + 106 + 81 = 239
        expected = 0.52 * 100 + 0.53 * 200 + 0.54 * 150
        assert depth == pytest.approx(expected)

    def test_realistic_book_scenario(self, analyzer):
        """Test with realistic crypto prediction market book."""
        bids = [
            (0.49, 500.0),
            (0.48, 300.0),
            (0.47, 200.0),
        ]
        asks = [
            (0.51, 400.0),
            (0.52, 350.0),
            (0.53, 250.0),
        ]

        # Test all metrics
        spread = analyzer.half_spread(bids, asks)
        mid = analyzer.mid_price(bids, asks)
        imbalance = analyzer.book_imbalance(bids, asks, depth=3)
        impact = analyzer.market_impact(600.0, asks)
        depth_bid = analyzer.visible_depth(bids, levels=3)
        depth_ask = analyzer.visible_depth(asks, levels=3)

        assert spread == pytest.approx(0.01)  # (0.51 - 0.49) / 2
        assert mid == pytest.approx(0.50)  # (0.49 + 0.51) / 2
        # Bid volume: 500+300+200=1000, Ask volume: 400+350+250=1000
        assert imbalance == pytest.approx(0.0)
        # Fill 400@0.51 + 200@0.52 = 204+104=308, avg=308/600=0.5133...
        assert 0.51 <= impact <= 0.52
        assert depth_bid > 0
        assert depth_ask > 0
