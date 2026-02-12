"""Active market state machine and registry."""

import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class MarketState(Enum):
    """Market lifecycle states."""

    ACTIVE = "active"
    SETTLING = "settling"
    SETTLED = "settled"


@dataclass
class ActiveMarket:
    """Active market metadata and current state."""

    symbol: str  # e.g., "BTC"
    strike: float  # Strike price
    window_start: int  # Unix timestamp of window start
    event_id: str  # Unique event identifier
    condition_id: str  # Market condition ID
    token_id_yes: str  # Yes token ID
    token_id_no: str  # No token ID
    state: MarketState = MarketState.ACTIVE
    best_bid_yes: Optional[float] = None
    best_ask_yes: Optional[float] = None
    best_bid_no: Optional[float] = None
    best_ask_no: Optional[float] = None
    last_updated: Optional[float] = None
    question: str = ""  # Market question text
    direction: str = "above"  # "above" or "below"

    def update_book(
        self,
        token_id: str,
        bid: Optional[float] = None,
        ask: Optional[float] = None,
    ) -> None:
        """
        Update order book for this market.

        Args:
            token_id: Token ID being updated (yes or no)
            bid: Best bid price
            ask: Best ask price
        """
        import time

        if token_id == self.token_id_yes:
            if bid is not None:
                self.best_bid_yes = bid
            if ask is not None:
                self.best_ask_yes = ask
        elif token_id == self.token_id_no:
            if bid is not None:
                self.best_bid_no = bid
            if ask is not None:
                self.best_ask_no = ask

        self.last_updated = time.time()

    @property
    def market_slug(self) -> str:
        """Generate market slug from symbol, direction, and window."""
        return f"{self.symbol.lower()}-{self.direction}-15m-{self.window_start}"

    @property
    def time_to_expiry_s(self) -> float:
        """Seconds until this market's window expires."""
        import time as _time
        expiry = self.window_start + 900
        return max(0.0, expiry - _time.time())

    def get_mid_price_yes(self) -> Optional[float]:
        """Calculate mid price for yes token."""
        if self.best_bid_yes is not None and self.best_ask_yes is not None:
            return (self.best_bid_yes + self.best_ask_yes) / 2
        return None

    def get_mid_price_no(self) -> Optional[float]:
        """Calculate mid price for no token."""
        if self.best_bid_no is not None and self.best_ask_no is not None:
            return (self.best_bid_no + self.best_ask_no) / 2
        return None

    def get_spread_yes(self) -> Optional[float]:
        """Calculate spread for yes token."""
        if self.best_bid_yes is not None and self.best_ask_yes is not None:
            return self.best_ask_yes - self.best_bid_yes
        return None

    def get_spread_no(self) -> Optional[float]:
        """Calculate spread for no token."""
        if self.best_bid_no is not None and self.best_ask_no is not None:
            return self.best_ask_no - self.best_bid_no
        return None


class MarketRegistry:
    """Thread-safe registry of active markets."""

    def __init__(self):
        """Initialize market registry."""
        self._markets: dict[str, ActiveMarket] = {}
        self._token_to_event: dict[str, str] = {}
        self._symbol_index: dict[str, set[str]] = {}
        self._lock = threading.Lock()
        logger.info("market_registry_initialized")

    def register(self, market: ActiveMarket) -> None:
        """
        Register a new active market.

        Args:
            market: ActiveMarket instance to register
        """
        with self._lock:
            event_id = market.event_id

            # Check if already registered
            if event_id in self._markets:
                logger.debug("market_already_registered", event_id=event_id)
                return

            # Add to main registry
            self._markets[event_id] = market

            # Build token ID index
            self._token_to_event[market.token_id_yes] = event_id
            self._token_to_event[market.token_id_no] = event_id

            # Build symbol index
            if market.symbol not in self._symbol_index:
                self._symbol_index[market.symbol] = set()
            self._symbol_index[market.symbol].add(event_id)

            logger.info(
                "market_registered",
                event_id=event_id,
                symbol=market.symbol,
                strike=market.strike,
                window_start=market.window_start,
            )

    def retire(self, event_id: str) -> Optional[ActiveMarket]:
        """
        Retire a market from the registry.

        Args:
            event_id: Event ID to retire

        Returns:
            The retired market or None if not found
        """
        with self._lock:
            market = self._markets.pop(event_id, None)

            if market:
                # Remove from token index
                self._token_to_event.pop(market.token_id_yes, None)
                self._token_to_event.pop(market.token_id_no, None)

                # Remove from symbol index
                if market.symbol in self._symbol_index:
                    self._symbol_index[market.symbol].discard(event_id)
                    if not self._symbol_index[market.symbol]:
                        del self._symbol_index[market.symbol]

                logger.info("market_retired", event_id=event_id, symbol=market.symbol)

            return market

    def get_active(self) -> list[ActiveMarket]:
        """
        Get all active markets.

        Returns:
            List of all active markets
        """
        with self._lock:
            return list(self._markets.values())

    def get_by_event_id(self, event_id: str) -> Optional[ActiveMarket]:
        """
        Get market by event ID.

        Args:
            event_id: Event ID to lookup

        Returns:
            ActiveMarket or None if not found
        """
        with self._lock:
            return self._markets.get(event_id)

    def get_by_token(self, token_id: str) -> Optional[ActiveMarket]:
        """
        Get market by token ID.

        Args:
            token_id: Token ID to lookup (yes or no token)

        Returns:
            ActiveMarket or None if not found
        """
        with self._lock:
            event_id = self._token_to_event.get(token_id)
            if event_id:
                return self._markets.get(event_id)
            return None

    def get_by_symbol(self, symbol: str) -> list[ActiveMarket]:
        """
        Get all markets for a given symbol.

        Args:
            symbol: Crypto symbol (e.g., "BTC")

        Returns:
            List of active markets for the symbol
        """
        with self._lock:
            event_ids = self._symbol_index.get(symbol, set())
            return [self._markets[eid] for eid in event_ids if eid in self._markets]

    def update_book(
        self,
        token_id: str,
        bid: Optional[float] = None,
        ask: Optional[float] = None,
    ) -> bool:
        """
        Update order book for a market by token ID.

        Args:
            token_id: Token ID being updated
            bid: Best bid price
            ask: Best ask price

        Returns:
            True if market was found and updated, False otherwise
        """
        with self._lock:
            event_id = self._token_to_event.get(token_id)
            if not event_id:
                return False

            market = self._markets.get(event_id)
            if not market:
                return False

            market.update_book(token_id, bid, ask)
            return True

    def update_state(self, event_id: str, state: MarketState) -> bool:
        """
        Update market state.

        Args:
            event_id: Event ID to update
            state: New market state

        Returns:
            True if market was found and updated, False otherwise
        """
        with self._lock:
            market = self._markets.get(event_id)
            if not market:
                return False

            old_state = market.state
            market.state = state

            logger.info(
                "market_state_updated",
                event_id=event_id,
                old_state=old_state.value,
                new_state=state.value,
            )
            return True

    @property
    def count(self) -> int:
        """Get total number of active markets."""
        with self._lock:
            return len(self._markets)

    def clear(self) -> None:
        """Clear all markets from registry."""
        with self._lock:
            count = len(self._markets)
            self._markets.clear()
            self._token_to_event.clear()
            self._symbol_index.clear()
            logger.info("market_registry_cleared", count=count)
