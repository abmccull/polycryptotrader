"""Unit tests for signal aggregation and ranking."""

from __future__ import annotations

from polybot.config import Settings
from polybot.strategy.base import BaseStrategy, MarketState, Signal
from polybot.strategy.decision_engine import DecisionEngine


def _signal(token_id: str, ev: float, strategy_name: str = "threshold") -> Signal:
    return Signal(
        strategy_name=strategy_name,
        symbol="BTC",
        market_slug="btc-above-15m-1",
        token_id=token_id,
        side="BUY_YES",
        pi_true=0.60,
        market_price=0.50,
        ev=ev,
        sigma=0.40,
        time_to_expiry_s=300.0,
        confidence=0.5,
        event_id="evt-1",
    )


class _StaticStrategy(BaseStrategy):
    def __init__(self, signals: list[Signal]) -> None:
        self._signals = signals

    def evaluate(self, state: MarketState) -> list[Signal]:
        return list(self._signals)


class _BrokenStrategy(BaseStrategy):
    def evaluate(self, state: MarketState) -> list[Signal]:
        raise RuntimeError("strategy failed")


def _empty_state() -> MarketState:
    return MarketState(
        spot_prices={"BTC": 100_000.0},
        books={},
        active_markets=[],
        sigma={"BTC": 0.4},
        timestamp=0.0,
    )


class TestDecisionEngine:
    def test_filters_below_min_ev(self) -> None:
        settings = Settings()
        engine = DecisionEngine(settings, [_StaticStrategy([_signal("tok-a", 0.01)])])
        assert engine.run_cycle(_empty_state()) == []

    def test_ranks_by_ev_descending(self) -> None:
        settings = Settings()
        engine = DecisionEngine(
            settings,
            [_StaticStrategy([_signal("tok-a", 0.03), _signal("tok-b", 0.08)])],
        )
        ranked = engine.run_cycle(_empty_state())
        assert [s.token_id for s in ranked] == ["tok-b", "tok-a"]

    def test_deduplicates_keeping_highest_ev(self) -> None:
        settings = Settings()
        engine = DecisionEngine(
            settings,
            [
                _StaticStrategy([_signal("tok-a", 0.03, "threshold")]),
                _StaticStrategy([_signal("tok-a", 0.09, "relative_value")]),
            ],
        )
        ranked = engine.run_cycle(_empty_state())
        assert len(ranked) == 1
        assert ranked[0].ev == 0.09
        assert ranked[0].strategy_name == "relative_value"

    def test_strategy_exception_does_not_abort_cycle(self) -> None:
        settings = Settings()
        engine = DecisionEngine(
            settings,
            [_BrokenStrategy(), _StaticStrategy([_signal("tok-a", 0.05)])],
        )
        ranked = engine.run_cycle(_empty_state())
        assert len(ranked) == 1
        assert ranked[0].token_id == "tok-a"
