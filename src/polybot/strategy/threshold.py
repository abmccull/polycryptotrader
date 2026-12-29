"""Threshold strategy: GBM probability vs market price with min EV threshold."""

from __future__ import annotations

from polybot.config import Settings
from polybot.models.probability import ProbabilityEngine
from polybot.strategy.base import BaseStrategy, BookSnapshot, MarketState, Signal
from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class ThresholdStrategy(BaseStrategy):
    """
    Strategy A: Compare GBM model probability to market price.

    Generates signals when:
    - pi_true > market_ask + fees + spread + min_ev (BUY_YES)
    - (1-pi_true) > (1-market_bid) + fees + spread + min_ev (BUY_NO)
    """

    def __init__(
        self,
        settings: Settings,
        probability_engine: ProbabilityEngine,
    ) -> None:
        """
        Initialize threshold strategy.

        Args:
            settings: Application settings
            probability_engine: Probability computation engine
        """
        self.settings = settings
        self.probability_engine = probability_engine
        self.min_ev = settings.strategy.min_ev
        self.fee_rate = settings.fees.fee_rate

        logger.info(
            "threshold_strategy_initialized",
            min_ev=self.min_ev,
            fee_rate=self.fee_rate,
        )

    def evaluate(self, state: MarketState) -> list[Signal]:
        """
        Evaluate all active markets and generate signals.

        Args:
            state: Current market state

        Returns:
            List of trading signals
        """
        signals = []

        for market in state.active_markets:
            # Extract market attributes
            symbol = market.symbol
            market_slug = market.market_slug
            event_id = market.event_id
            condition_id = getattr(market, "condition_id", "")
            strike = market.strike
            window_start = market.window_start
            time_to_expiry_s = market.time_to_expiry_s

            # Get current spot price
            spot = state.spot_prices.get(symbol)
            if spot is None:
                logger.warning(
                    "missing_spot_price",
                    symbol=symbol,
                    market_slug=market_slug,
                )
                continue

            # Get current volatility
            sigma = state.sigma.get(symbol)
            if sigma is None:
                logger.warning(
                    "missing_volatility",
                    symbol=symbol,
                    market_slug=market_slug,
                )
                continue

            # Compute model probability
            pi_true = self.probability_engine.compute_probability(
                spot=spot,
                strike=strike,
                sigma=sigma,
                seconds_remaining=time_to_expiry_s,
            )

            # Get YES token book
            token_id_yes = market.token_id_yes
            book_yes = state.books.get(token_id_yes)
            if book_yes is None:
                logger.debug(
                    "missing_book_yes",
                    token_id=token_id_yes,
                    market_slug=market_slug,
                )
                continue

            # Check BUY_YES signal
            signal_yes = self._check_buy_yes(
                symbol=symbol,
                market_slug=market_slug,
                event_id=event_id,
                condition_id=condition_id,
                token_id=token_id_yes,
                strike=strike,
                window_start=window_start,
                pi_true=pi_true,
                book=book_yes,
                sigma=sigma,
                time_to_expiry_s=time_to_expiry_s,
            )
            if signal_yes:
                signals.append(signal_yes)

            # Get NO token book
            token_id_no = market.token_id_no
            book_no = state.books.get(token_id_no)
            if book_no is None:
                logger.debug(
                    "missing_book_no",
                    token_id=token_id_no,
                    market_slug=market_slug,
                )
                continue

            # Check BUY_NO signal
            signal_no = self._check_buy_no(
                symbol=symbol,
                market_slug=market_slug,
                event_id=event_id,
                condition_id=condition_id,
                token_id=token_id_no,
                strike=strike,
                window_start=window_start,
                pi_true=pi_true,
                book=book_no,
                sigma=sigma,
                time_to_expiry_s=time_to_expiry_s,
            )
            if signal_no:
                signals.append(signal_no)

        logger.info(
            "threshold_strategy_evaluated",
            markets_checked=len(state.active_markets),
            signals_generated=len(signals),
        )

        return signals

    def _check_buy_yes(
        self,
        symbol: str,
        market_slug: str,
        event_id: str,
        condition_id: str,
        token_id: str,
        strike: float,
        window_start: int,
        pi_true: float,
        book: BookSnapshot,
        sigma: float,
        time_to_expiry_s: float,
    ) -> Signal | None:
        """
        Check if BUY_YES signal should be generated.

        Condition: pi_true > market_ask + fee + spread + min_ev

        Args:
            symbol: Asset symbol
            market_slug: Market identifier
            event_id: Polymarket event ID
            condition_id: Polymarket condition ID
            token_id: YES token ID
            strike: Strike price
            window_start: Window start timestamp
            pi_true: Model probability
            book: Order book snapshot
            sigma: Volatility
            time_to_expiry_s: Time to expiry in seconds

        Returns:
            Signal if conditions met, else None
        """
        market_ask = book.best_ask
        spread = book.spread

        # Calculate total cost using the parabolic taker fee curve
        taker_fee = market_ask * (1.0 - market_ask) * self.fee_rate
        total_cost = market_ask + taker_fee + spread

        # Calculate expected value
        ev = pi_true - total_cost

        # Check if EV meets minimum threshold
        if ev < self.min_ev:
            return None

        # Calculate confidence as distance from market price
        confidence = abs(pi_true - market_ask)

        logger.debug(
            "buy_yes_signal_generated",
            symbol=symbol,
            market_slug=market_slug,
            pi_true=pi_true,
            market_ask=market_ask,
            ev=ev,
            confidence=confidence,
        )

        return Signal(
            strategy_name="threshold",
            symbol=symbol,
            market_slug=market_slug,
            token_id=token_id,
            side="BUY_YES",
            pi_true=pi_true,
            market_price=market_ask,
            ev=ev,
            sigma=sigma,
            time_to_expiry_s=time_to_expiry_s,
            confidence=confidence,
            event_id=event_id,
            condition_id=condition_id,
            strike=strike,
            window_start=window_start,
        )

    def _check_buy_no(
        self,
        symbol: str,
        market_slug: str,
        event_id: str,
        condition_id: str,
        token_id: str,
        strike: float,
        window_start: int,
        pi_true: float,
        book: BookSnapshot,
        sigma: float,
        time_to_expiry_s: float,
    ) -> Signal | None:
        """
        Check if BUY_NO signal should be generated.

        Condition: (1-pi_true) > (1-market_bid_yes) + fee + spread + min_ev

        Note: We use the NO token book, so we check against the NO ask price.
        The equivalent check is: pi_true < market_bid - fee - spread - min_ev

        Args:
            symbol: Asset symbol
            market_slug: Market identifier
            event_id: Polymarket event ID
            condition_id: Polymarket condition ID
            token_id: NO token ID
            strike: Strike price
            window_start: Window start timestamp
            pi_true: Model probability (of YES)
            book: Order book snapshot for NO token
            sigma: Volatility
            time_to_expiry_s: Time to expiry in seconds

        Returns:
            Signal if conditions met, else None
        """
        # For NO token, we buy at the ask price
        market_ask_no = book.best_ask
        spread = book.spread

        # Probability of NO occurring
        pi_no = 1.0 - pi_true

        # Calculate total cost using the parabolic taker fee curve
        taker_fee = market_ask_no * (1.0 - market_ask_no) * self.fee_rate
        total_cost = market_ask_no + taker_fee + spread

        # Calculate expected value for buying NO
        ev = pi_no - total_cost

        # Check if EV meets minimum threshold
        if ev < self.min_ev:
            return None

        # Calculate confidence
        confidence = abs(pi_no - market_ask_no)

        logger.debug(
            "buy_no_signal_generated",
            symbol=symbol,
            market_slug=market_slug,
            pi_true=pi_true,
            pi_no=pi_no,
            market_ask_no=market_ask_no,
            ev=ev,
            confidence=confidence,
        )

        return Signal(
            strategy_name="threshold",
            symbol=symbol,
            market_slug=market_slug,
            token_id=token_id,
            side="BUY_NO",
            pi_true=pi_true,
            market_price=market_ask_no,
            ev=ev,
            sigma=sigma,
            time_to_expiry_s=time_to_expiry_s,
            confidence=confidence,
            event_id=event_id,
            condition_id=condition_id,
            strike=strike,
            window_start=window_start,
        )
