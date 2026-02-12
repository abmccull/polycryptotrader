"""Position manager: tracks per-market exposure and enforces limits."""

from __future__ import annotations

from polybot.config import Settings
from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class PositionManager:
    """
    Tracks per-token and per-market exposure.

    Responsibilities:
    - Track exposure by token_id and event_id
    - Enforce single market exposure limits
    - Provide exposure queries for risk checks
    """

    def __init__(self, settings: Settings | None = None) -> None:
        """
        Initialize position manager.

        Args:
            settings: Application settings (optional)
        """
        self.settings = settings

        # Track exposure by token_id
        self.token_exposure: dict[str, float] = {}

        # Track exposure by event_id (aggregates all tokens in that market)
        self.event_exposure: dict[str, float] = {}

        # Map token_id to event_id for cleanup
        self.token_to_event: dict[str, str] = {}

        logger.info("position_manager_initialized")

    def add_exposure(
        self,
        token_id: str,
        event_id: str,
        cost: float,
    ) -> None:
        """
        Add exposure to a token and market.

        Args:
            token_id: Token identifier
            event_id: Market event identifier
            cost: Position cost
        """
        # Add to token exposure
        current_token = self.token_exposure.get(token_id, 0.0)
        self.token_exposure[token_id] = current_token + cost

        # Add to event exposure
        current_event = self.event_exposure.get(event_id, 0.0)
        self.event_exposure[event_id] = current_event + cost

        # Track mapping
        self.token_to_event[token_id] = event_id

        logger.debug(
            "exposure_added",
            token_id=token_id,
            event_id=event_id,
            cost=cost,
            token_total=self.token_exposure[token_id],
            event_total=self.event_exposure[event_id],
        )

    def remove_exposure(self, token_id: str, cost: float) -> None:
        """
        Remove exposure from a token and its associated market.

        Args:
            token_id: Token identifier
            cost: Position cost to remove
        """
        # Get associated event_id
        event_id = self.token_to_event.get(token_id)

        # Remove from token exposure
        current_token = self.token_exposure.get(token_id, 0.0)
        self.token_exposure[token_id] = max(0.0, current_token - cost)

        # Remove from event exposure if we know the event
        if event_id:
            current_event = self.event_exposure.get(event_id, 0.0)
            self.event_exposure[event_id] = max(0.0, current_event - cost)

        logger.debug(
            "exposure_removed",
            token_id=token_id,
            event_id=event_id,
            cost=cost,
            token_remaining=self.token_exposure.get(token_id, 0.0),
            event_remaining=self.event_exposure.get(event_id, 0.0) if event_id else None,
        )

    def get_market_exposure(self, event_id: str) -> float:
        """
        Get total exposure to a specific market.

        Args:
            event_id: Market event identifier

        Returns:
            Total exposure to the market
        """
        exposure = self.event_exposure.get(event_id, 0.0)

        logger.debug(
            "market_exposure_queried",
            event_id=event_id,
            exposure=exposure,
        )

        return exposure

    def get_token_exposure(self, token_id: str) -> float:
        """
        Get exposure to a specific token.

        Args:
            token_id: Token identifier

        Returns:
            Total exposure to the token
        """
        exposure = self.token_exposure.get(token_id, 0.0)

        logger.debug(
            "token_exposure_queried",
            token_id=token_id,
            exposure=exposure,
        )

        return exposure

    def can_add(
        self,
        event_id: str,
        cost: float,
        portfolio_value: float,
        max_pct: float,
    ) -> bool:
        """
        Check if adding exposure would exceed market limit.

        Args:
            event_id: Market event identifier
            cost: Proposed position cost
            portfolio_value: Total portfolio value
            max_pct: Maximum allowed percentage (e.g., 0.15 for 15%)

        Returns:
            True if exposure can be added, False otherwise
        """
        if portfolio_value <= 0:
            logger.warning(
                "can_add_check_zero_portfolio",
                event_id=event_id,
            )
            return False

        current_exposure = self.get_market_exposure(event_id)
        new_exposure = current_exposure + cost
        new_pct = new_exposure / portfolio_value

        allowed = new_pct <= max_pct

        logger.debug(
            "can_add_check",
            event_id=event_id,
            cost=cost,
            current_exposure=current_exposure,
            new_exposure=new_exposure,
            portfolio_value=portfolio_value,
            new_pct=new_pct,
            max_pct=max_pct,
            allowed=allowed,
        )

        return allowed

    def get_total_exposure(self) -> float:
        """
        Get total exposure across all markets.

        Returns:
            Total exposure
        """
        total = sum(self.event_exposure.values())

        logger.debug(
            "total_exposure_queried",
            total=total,
        )

        return total

    def clear_market(self, event_id: str) -> None:
        """
        Clear all exposure for a market (e.g., after resolution).

        Args:
            event_id: Market event identifier
        """
        # Remove event exposure
        if event_id in self.event_exposure:
            del self.event_exposure[event_id]

        # Find and remove associated tokens
        tokens_to_remove = [
            token_id
            for token_id, mapped_event_id in self.token_to_event.items()
            if mapped_event_id == event_id
        ]

        for token_id in tokens_to_remove:
            if token_id in self.token_exposure:
                del self.token_exposure[token_id]
            if token_id in self.token_to_event:
                del self.token_to_event[token_id]

        logger.info(
            "market_cleared",
            event_id=event_id,
            tokens_removed=len(tokens_to_remove),
        )
