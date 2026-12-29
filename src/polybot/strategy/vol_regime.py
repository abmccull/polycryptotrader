"""Strategy C: Volatility regime detection.

When GARCH sigma >> implied vol (trailing 1h sigma), buy cheap wings
(tokens priced <0.10 or >0.90). These are "lottery" payoffs that
benefit from persistent high volatility.
"""

from __future__ import annotations

from polybot.strategy.base import BaseStrategy, MarketState, Signal
from polybot.utils.logging import get_logger

log = get_logger("strategy.vol_regime")


class VolRegimeStrategy(BaseStrategy):
    """Buy wings when realized vol significantly exceeds implied vol."""

    def __init__(
        self,
        vol_multiplier: float = 1.5,
        min_ev: float = 0.02,
        fee_rate: float = 0.0625,
        wing_threshold_low: float = 0.10,
        wing_threshold_high: float = 0.90,
    ) -> None:
        self.vol_multiplier = vol_multiplier
        self.min_ev = min_ev
        self.fee_rate = fee_rate
        self.wing_threshold_low = wing_threshold_low
        self.wing_threshold_high = wing_threshold_high
        self._trailing_sigma: dict[str, float] = {}

    def update_trailing_sigma(self, symbol: str, sigma_1h: float) -> None:
        """Update the trailing 1-hour realized volatility for comparison."""
        self._trailing_sigma[symbol] = sigma_1h

    def evaluate(self, state: MarketState) -> list[Signal]:
        signals: list[Signal] = []

        for symbol, garch_sigma in state.sigma.items():
            trailing = self._trailing_sigma.get(symbol)
            if trailing is None or trailing <= 0:
                continue

            # Check if vol regime is elevated
            if garch_sigma < self.vol_multiplier * trailing:
                continue

            log.info(
                "vol_regime_elevated",
                symbol=symbol,
                garch_sigma=round(garch_sigma, 4),
                trailing_sigma=round(trailing, 4),
                ratio=round(garch_sigma / trailing, 2),
            )

            spot = state.spot_prices.get(symbol)
            if spot is None:
                continue

            # Look for cheap wings
            for mkt in state.active_markets:
                if mkt.symbol != symbol:
                    continue

                # Check YES token (OTM wing = deep OTM, cheap price)
                yes_book = state.books.get(mkt.token_id_yes)
                if yes_book and yes_book.best_ask is not None:
                    price = yes_book.best_ask
                    if price < self.wing_threshold_low:
                        # Cheap OTM YES wing - buy if vol makes it plausible
                        fee = self._taker_fee(price)
                        # In high vol, the "true" probability is higher than market implies
                        implied_prob = price + fee
                        vol_adjusted_prob = implied_prob * (garch_sigma / trailing)
                        ev = vol_adjusted_prob - price - fee

                        if ev > self.min_ev:
                            signals.append(Signal(
                                strategy_name="vol_regime",
                                symbol=symbol,
                                market_slug=getattr(mkt, 'market_slug', ''),
                                token_id=mkt.token_id_yes,
                                side="BUY_YES",
                                pi_true=min(1.0, max(0.0, vol_adjusted_prob)),
                                market_price=price,
                                ev=ev,
                                sigma=garch_sigma,
                                time_to_expiry_s=0.0,
                                confidence=min(ev / 0.05, 1.0),
                                event_id=mkt.event_id,
                                strike=mkt.strike,
                                window_start=mkt.window_start,
                            ))

                    elif price > self.wing_threshold_high:
                        # Expensive deep ITM YES - buy NO wing instead
                        no_book = state.books.get(mkt.token_id_no)
                        if no_book and no_book.best_ask is not None:
                            no_price = no_book.best_ask
                            if no_price < self.wing_threshold_low:
                                fee = self._taker_fee(no_price)
                                implied_prob = no_price + fee
                                vol_adjusted_prob = implied_prob * (garch_sigma / trailing)
                                ev = vol_adjusted_prob - no_price - fee

                                if ev > self.min_ev:
                                    signals.append(Signal(
                                        strategy_name="vol_regime",
                                        symbol=symbol,
                                        market_slug=getattr(mkt, 'market_slug', ''),
                                        token_id=mkt.token_id_no,
                                        side="BUY_NO",
                                        pi_true=min(1.0, max(0.0, vol_adjusted_prob)),
                                        market_price=no_price,
                                        ev=ev,
                                        sigma=garch_sigma,
                                        time_to_expiry_s=0.0,
                                        confidence=min(ev / 0.05, 1.0),
                                        event_id=mkt.event_id,
                                        strike=mkt.strike,
                                        window_start=mkt.window_start,
                                    ))

        return signals

    def _taker_fee(self, p: float) -> float:
        return p * (1 - p) * self.fee_rate
