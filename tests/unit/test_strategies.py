"""Unit tests for threshold, relative-value, vol-regime, and latency strategies."""

from __future__ import annotations

from polybot.config import Settings
from polybot.market_sync.market_registry import ActiveMarket
from polybot.models.probability import ProbabilityEngine
from polybot.strategy.base import BookSnapshot, MarketState
from polybot.strategy.latency_edge import LatencyEdgeStrategy
from polybot.strategy.relative_value import RelativeValueStrategy
from polybot.strategy.threshold import ThresholdStrategy
from polybot.strategy.vol_regime import VolRegimeStrategy


def _book(bid: float, ask: float) -> BookSnapshot:
    return BookSnapshot(
        bids=[(bid, 100.0)],
        asks=[(ask, 100.0)],
        best_bid=bid,
        best_ask=ask,
        timestamp=0.0,
    )


def _market(
    *,
    event_id: str = "evt-1",
    strike: float = 100_000.0,
    yes: str = "yes-1",
    no: str = "no-1",
    window_start: int = 1_739_289_600,
) -> ActiveMarket:
    return ActiveMarket(
        symbol="BTC",
        strike=strike,
        window_start=window_start,
        event_id=event_id,
        condition_id=event_id,
        token_id_yes=yes,
        token_id_no=no,
    )


class TestThresholdStrategy:
    def test_emits_buy_yes_when_model_exceeds_ask_and_costs(self) -> None:
        settings = Settings()
        strategy = ThresholdStrategy(settings, ProbabilityEngine())
        market = _market()
        state = MarketState(
            spot_prices={"BTC": 110_000.0},
            books={"yes-1": _book(0.40, 0.42), "no-1": _book(0.56, 0.58)},
            active_markets=[market],
            sigma={"BTC": 0.20},
            timestamp=0.0,
        )
        signals = strategy.evaluate(state)
        assert any(s.side == "BUY_YES" for s in signals)

    def test_skips_market_without_spot(self) -> None:
        settings = Settings()
        strategy = ThresholdStrategy(settings, ProbabilityEngine())
        state = MarketState(
            spot_prices={},
            books={"yes-1": _book(0.40, 0.42), "no-1": _book(0.56, 0.58)},
            active_markets=[_market()],
            sigma={"BTC": 0.20},
            timestamp=0.0,
        )
        assert strategy.evaluate(state) == []


class TestRelativeValueStrategy:
    def test_detects_inverted_strike_prices(self) -> None:
        strategy = RelativeValueStrategy(min_ev=0.01, fee_rate=0.0625)
        lower = _market(event_id="low", strike=100_000.0, yes="yes-low", no="no-low")
        upper = _market(event_id="high", strike=101_000.0, yes="yes-high", no="no-high")
        state = MarketState(
            spot_prices={"BTC": 100_500.0},
            books={
                "yes-low": _book(0.48, 0.50),
                "yes-high": _book(0.58, 0.60),
                "no-high": _book(0.38, 0.40),
            },
            active_markets=[lower, upper],
            sigma={"BTC": 0.4},
            timestamp=0.0,
        )
        signals = strategy.evaluate(state)
        sides = {(s.token_id, s.side) for s in signals}
        assert ("yes-low", "BUY_YES") in sides
        assert ("no-high", "BUY_NO") in sides


class TestVolRegimeStrategy:
    def test_clamps_probability_and_buys_cheap_wing(self) -> None:
        strategy = VolRegimeStrategy(vol_multiplier=1.5, min_ev=0.01)
        strategy.update_trailing_sigma("BTC", 0.20)
        market = _market()
        state = MarketState(
            spot_prices={"BTC": 100_000.0},
            books={"yes-1": _book(0.04, 0.05), "no-1": _book(0.94, 0.95)},
            active_markets=[market],
            sigma={"BTC": 0.50},
            timestamp=0.0,
        )
        signals = strategy.evaluate(state)
        assert signals
        assert all(0.0 <= s.pi_true <= 1.0 for s in signals)
        assert signals[0].side == "BUY_YES"


class TestLatencyEdgeStrategy:
    def test_requires_spot_move_and_stale_book(self) -> None:
        strategy = LatencyEdgeStrategy(min_move_pct=0.001, min_staleness_ms=500, min_ev=0.001)
        market = _market()
        first = MarketState(
            spot_prices={"BTC": 100_000.0},
            books={"yes-1": _book(0.49, 0.51), "no-1": _book(0.48, 0.50)},
            active_markets=[market],
            sigma={"BTC": 0.4},
            timestamp=0.0,
        )
        assert strategy.evaluate(first) == []

        strategy.update_book_ts("yes-1", 0.0)
        second = MarketState(
            spot_prices={"BTC": 102_000.0},
            books={"yes-1": _book(0.49, 0.51), "no-1": _book(0.48, 0.50)},
            active_markets=[market],
            sigma={"BTC": 0.4},
            timestamp=0.0,
        )
        signals = strategy.evaluate(second)
        assert signals
        assert signals[0].strategy_name == "latency_edge"
