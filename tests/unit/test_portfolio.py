"""Unit tests for portfolio risk gates."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from polybot.config import RiskConfig, Settings
from polybot.risk.portfolio import Portfolio
from polybot.risk.position_manager import PositionManager


def _settings() -> Settings:
    return Settings(
        bankroll=100.0,
        risk=RiskConfig(
            max_drawdown_pct=0.25,
            max_single_market_pct=0.15,
            max_total_deployed_pct=0.50,
            consecutive_loss_limit=3,
            circuit_breaker_minutes=30,
        ),
    )


class TestPortfolio:
    def test_allows_trade_within_limits(self) -> None:
        portfolio = Portfolio(_settings())
        allowed, reason = portfolio.can_trade("evt-1", 10.0)
        assert allowed
        assert reason == ""

    def test_blocks_single_market_overexposure(self) -> None:
        portfolio = Portfolio(_settings())
        allowed, reason = portfolio.can_trade("evt-1", 20.0)
        assert not allowed
        assert "Market exposure" in reason

    def test_blocks_total_deployed_limit(self) -> None:
        portfolio = Portfolio(_settings())
        portfolio.add_market_exposure("evt-1", 15.0)
        portfolio.add_market_exposure("evt-2", 15.0)
        portfolio.add_market_exposure("evt-3", 15.0)
        allowed, reason = portfolio.can_trade("evt-4", 10.0)
        assert not allowed
        assert "Total deployed" in reason

    def test_circuit_breaker_after_consecutive_losses(self) -> None:
        portfolio = Portfolio(_settings())
        portfolio.record_outcome(False)
        portfolio.record_outcome(False)
        portfolio.record_outcome(False)
        assert portfolio.is_circuit_breaker_active()
        allowed, reason = portfolio.can_trade("evt-1", 5.0)
        assert not allowed
        assert "Circuit breaker" in reason

    def test_circuit_breaker_expires(self) -> None:
        portfolio = Portfolio(_settings())
        portfolio.activate_circuit_breaker()
        portfolio.circuit_breaker_until = datetime.now(UTC).replace(tzinfo=None) - timedelta(
            minutes=1
        )
        assert not portfolio.is_circuit_breaker_active()

    def test_remove_exposure_floors_at_zero(self) -> None:
        portfolio = Portfolio(_settings())
        portfolio.add_market_exposure("evt-1", 10.0)
        portfolio.remove_market_exposure("evt-1", 25.0)
        assert portfolio.market_exposure["evt-1"] == 0.0


class TestPositionManager:
    def test_tracks_token_and_event_exposure(self) -> None:
        manager = PositionManager()
        manager.add_exposure("tok-yes", "evt-1", 8.0)
        manager.add_exposure("tok-no", "evt-1", 4.0)
        assert manager.get_token_exposure("tok-yes") == 8.0
        assert manager.get_market_exposure("evt-1") == 12.0
        assert manager.get_total_exposure() == 12.0

    def test_can_add_respects_limit(self) -> None:
        manager = PositionManager()
        manager.add_exposure("tok-yes", "evt-1", 10.0)
        assert manager.can_add("evt-1", 4.0, portfolio_value=100.0, max_pct=0.15)
        assert not manager.can_add("evt-1", 6.0, portfolio_value=100.0, max_pct=0.15)

    def test_clear_market_removes_tokens(self) -> None:
        manager = PositionManager()
        manager.add_exposure("tok-yes", "evt-1", 8.0)
        manager.clear_market("evt-1")
        assert manager.get_market_exposure("evt-1") == 0.0
        assert manager.get_token_exposure("tok-yes") == 0.0
