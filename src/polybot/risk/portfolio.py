"""Portfolio tracker with balance, drawdown, and circuit breaker."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from polybot.config import Settings
from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class Portfolio:
    """
    Tracks portfolio state, including bankroll, deployed capital, and drawdown.

    Responsibilities:
    - Track current bankroll and deployed capital
    - Monitor peak value and drawdown
    - Track consecutive losses for circuit breaker
    - Enforce risk limits (max drawdown, single market exposure, total deployed)
    """

    def __init__(
        self,
        settings: Settings,
        db_manager: object | None = None,
    ) -> None:
        """
        Initialize portfolio tracker.

        Args:
            settings: Application settings
            db_manager: Database manager for querying positions and PnL
        """
        self.settings = settings
        self.db_manager = db_manager

        # Risk limits
        self.max_drawdown_pct = settings.risk.max_drawdown_pct
        self.max_single_market_pct = settings.risk.max_single_market_pct
        self.max_total_deployed_pct = settings.risk.max_total_deployed_pct
        self.consecutive_loss_limit = settings.risk.consecutive_loss_limit
        self.circuit_breaker_minutes = settings.risk.circuit_breaker_minutes

        # Initial bankroll
        self.initial_bankroll = settings.bankroll
        self.bankroll = settings.bankroll

        # Tracking state
        self.peak_value = settings.bankroll
        self.consecutive_losses = 0
        self.circuit_breaker_until: datetime | None = None

        # Per-market exposure tracking
        self.market_exposure: dict[str, float] = {}  # event_id -> deployed

        logger.info(
            "portfolio_initialized",
            initial_bankroll=self.initial_bankroll,
            max_drawdown_pct=self.max_drawdown_pct,
            max_single_market_pct=self.max_single_market_pct,
            max_total_deployed_pct=self.max_total_deployed_pct,
            consecutive_loss_limit=self.consecutive_loss_limit,
            circuit_breaker_minutes=self.circuit_breaker_minutes,
        )

    def get_value(self) -> float:
        """
        Get current portfolio value.

        Value = bankroll + realized PnL (from closed positions)

        If database is available, queries for total realized PnL.
        Otherwise returns current bankroll.

        Returns:
            Current portfolio value
        """
        if self.db_manager is None:
            return self.bankroll

        try:
            # Query total realized PnL from database
            realized_pnl = self._query_realized_pnl()
            value = self.initial_bankroll + realized_pnl

            logger.debug(
                "portfolio_value_computed",
                initial_bankroll=self.initial_bankroll,
                realized_pnl=realized_pnl,
                value=value,
            )

            return value
        except Exception as e:
            logger.error(
                "portfolio_value_query_error",
                error=str(e),
                exc_info=True,
            )
            return self.bankroll

    def get_deployed(self) -> float:
        """
        Get total deployed capital across all open positions.

        Returns:
            Total deployed capital
        """
        if self.db_manager is None:
            return sum(self.market_exposure.values())

        try:
            # Query from database
            deployed = self._query_deployed_capital()

            logger.debug(
                "deployed_capital_queried",
                deployed=deployed,
            )

            return deployed
        except Exception as e:
            logger.error(
                "deployed_capital_query_error",
                error=str(e),
                exc_info=True,
            )
            return sum(self.market_exposure.values())

    def get_drawdown_pct(self) -> float:
        """
        Calculate current drawdown percentage.

        Drawdown = (peak - current) / peak

        Returns:
            Drawdown as percentage (0.0 - 1.0)
        """
        current_value = self.get_value()

        # Update peak if we've reached new high
        if current_value > self.peak_value:
            self.peak_value = current_value
            logger.info(
                "new_portfolio_peak",
                peak_value=self.peak_value,
            )

        # Calculate drawdown
        if self.peak_value <= 0:
            return 0.0

        drawdown = (self.peak_value - current_value) / self.peak_value

        logger.debug(
            "drawdown_computed",
            peak_value=self.peak_value,
            current_value=current_value,
            drawdown_pct=drawdown,
        )

        return max(0.0, drawdown)

    def can_trade(self, event_id: str, size: float) -> tuple[bool, str]:
        """
        Check if a trade is allowed under current risk constraints.

        Checks:
        1. Circuit breaker not active
        2. Drawdown below max threshold
        3. Single market exposure below limit
        4. Total deployed capital below limit

        Args:
            event_id: Market event ID
            size: Proposed position size

        Returns:
            Tuple of (allowed, reason)
        """
        # Check circuit breaker
        if self.is_circuit_breaker_active():
            return (
                False,
                f"Circuit breaker active until {self.circuit_breaker_until}",
            )

        # Check drawdown
        drawdown = self.get_drawdown_pct()
        if drawdown >= self.max_drawdown_pct:
            return (
                False,
                f"Drawdown {drawdown:.2%} exceeds limit {self.max_drawdown_pct:.2%}",
            )

        # Check single market exposure
        portfolio_value = self.get_value()
        current_market_exposure = self.market_exposure.get(event_id, 0.0)
        new_market_exposure = current_market_exposure + size
        market_pct = new_market_exposure / portfolio_value if portfolio_value > 0 else 0.0

        if market_pct > self.max_single_market_pct:
            return (
                False,
                f"Market exposure {market_pct:.2%} would exceed limit {self.max_single_market_pct:.2%}",
            )

        # Check total deployed capital
        total_deployed = self.get_deployed()
        new_total_deployed = total_deployed + size
        deployed_pct = new_total_deployed / portfolio_value if portfolio_value > 0 else 0.0

        if deployed_pct > self.max_total_deployed_pct:
            return (
                False,
                f"Total deployed {deployed_pct:.2%} would exceed limit {self.max_total_deployed_pct:.2%}",
            )

        logger.debug(
            "trade_allowed",
            event_id=event_id,
            size=size,
            drawdown=drawdown,
            market_pct=market_pct,
            deployed_pct=deployed_pct,
        )

        return (True, "")

    def record_outcome(self, won: bool) -> None:
        """
        Record trade outcome and update consecutive loss counter.

        If consecutive losses exceed limit, activate circuit breaker.

        Args:
            won: True if trade was profitable, False otherwise
        """
        if won:
            self.consecutive_losses = 0
            logger.info(
                "trade_outcome_recorded",
                won=True,
                consecutive_losses=0,
            )
        else:
            self.consecutive_losses += 1
            logger.warning(
                "trade_outcome_recorded",
                won=False,
                consecutive_losses=self.consecutive_losses,
                limit=self.consecutive_loss_limit,
            )

            # Check if circuit breaker should activate
            if self.consecutive_losses >= self.consecutive_loss_limit:
                self.activate_circuit_breaker()

    def activate_circuit_breaker(self) -> None:
        """Activate circuit breaker for configured duration."""
        self.circuit_breaker_until = datetime.now(UTC).replace(tzinfo=None) + timedelta(
            minutes=self.circuit_breaker_minutes
        )

        logger.warning(
            "circuit_breaker_activated",
            consecutive_losses=self.consecutive_losses,
            until=self.circuit_breaker_until.isoformat(),
            duration_minutes=self.circuit_breaker_minutes,
        )

    def is_circuit_breaker_active(self) -> bool:
        """Check if circuit breaker is currently active."""
        if self.circuit_breaker_until is None:
            return False

        now = datetime.now(UTC).replace(tzinfo=None)
        if now >= self.circuit_breaker_until:
            logger.info(
                "circuit_breaker_expired",
                was_until=self.circuit_breaker_until.isoformat(),
            )
            self.circuit_breaker_until = None
            return False

        return True

    def add_market_exposure(self, event_id: str, cost: float) -> None:
        """
        Record exposure to a market.

        Args:
            event_id: Market event ID
            cost: Position cost
        """
        current = self.market_exposure.get(event_id, 0.0)
        self.market_exposure[event_id] = current + cost

        logger.debug(
            "market_exposure_added",
            event_id=event_id,
            cost=cost,
            total_market_exposure=self.market_exposure[event_id],
        )

    def remove_market_exposure(self, event_id: str, cost: float) -> None:
        """
        Remove exposure from a market.

        Args:
            event_id: Market event ID
            cost: Position cost
        """
        current = self.market_exposure.get(event_id, 0.0)
        self.market_exposure[event_id] = max(0.0, current - cost)

        logger.debug(
            "market_exposure_removed",
            event_id=event_id,
            cost=cost,
            remaining_market_exposure=self.market_exposure[event_id],
        )

    def _query_realized_pnl(self) -> float:
        """
        Query total realized PnL from database.

        Returns:
            Total realized PnL
        """
        # Placeholder - would query database for sum of pnl from closed positions
        # For now, return 0.0
        return 0.0

    def _query_deployed_capital(self) -> float:
        """
        Query total deployed capital from database.

        Returns:
            Total deployed capital
        """
        # Placeholder - would query database for sum of cost_basis from open positions
        # For now, return tracked exposure
        return sum(self.market_exposure.values())
