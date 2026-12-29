"""Strategy B: Cross-strike relative value arbitrage.

Scans all strikes for the same symbol/expiry. If BTC>100k YES is 0.50
and BTC>101k YES is 0.55, that's an inconsistency (higher strike should
have lower YES probability). Buy YES on the lower strike + BUY NO on the
higher strike for a risk-free spread.
"""

from __future__ import annotations

from typing import Any

from polybot.strategy.base import BaseStrategy, MarketState, Signal
from polybot.utils.logging import get_logger

log = get_logger("strategy.relative_value")


class RelativeValueStrategy(BaseStrategy):
    """Cross-strike inconsistency arbitrage."""

    def __init__(self, min_ev: float = 0.02, fee_rate: float = 0.0625) -> None:
        self.min_ev = min_ev
        self.fee_rate = fee_rate

    def evaluate(self, state: MarketState) -> list[Signal]:
        signals: list[Signal] = []

        # Group active markets by symbol and window
        groups: dict[tuple[str, int], list[Any]] = {}
        for mkt in state.active_markets:
            key = (mkt.symbol, mkt.window_start)
            groups.setdefault(key, []).append(mkt)

        for (symbol, window), markets in groups.items():
            if len(markets) < 2:
                continue

            # Sort by strike ascending
            sorted_mkts = sorted(markets, key=lambda m: m.strike)

            for i in range(len(sorted_mkts) - 1):
                lower = sorted_mkts[i]
                upper = sorted_mkts[i + 1]

                # Get YES ask prices
                lower_book = state.books.get(lower.token_id_yes)
                upper_book = state.books.get(upper.token_id_yes)
                if not lower_book or not upper_book:
                    continue
                if lower_book.best_ask is None or upper_book.best_ask is None:
                    continue

                lower_ask = lower_book.best_ask
                upper_ask = upper_book.best_ask

                # Inconsistency: higher strike YES should be cheaper
                # If upper YES > lower YES, that's mispriced
                if upper_ask > lower_ask:
                    fee_cost = (
                        self._taker_fee(lower_ask) + self._taker_fee(1 - upper_ask)
                    )
                    spread = upper_ask - lower_ask
                    ev = spread - fee_cost

                    if ev > self.min_ev:
                        # Buy YES on lower strike (more likely to be ITM)
                        signals.append(Signal(
                            strategy_name="relative_value",
                            symbol=symbol,
                            market_slug=lower.market_slug if hasattr(lower, 'market_slug') else "",
                            token_id=lower.token_id_yes,
                            side="BUY_YES",
                            pi_true=0.0,  # Not applicable for arb
                            market_price=lower_ask,
                            ev=ev,
                            sigma=state.sigma.get(symbol, 0.0),
                            time_to_expiry_s=0.0,
                            confidence=min(ev / 0.10, 1.0),
                            event_id=lower.event_id,
                            condition_id=lower.condition_id if hasattr(lower, 'condition_id') else "",
                            strike=lower.strike,
                            window_start=window,
                        ))
                        # Buy NO on upper strike
                        signals.append(Signal(
                            strategy_name="relative_value",
                            symbol=symbol,
                            market_slug=upper.market_slug if hasattr(upper, 'market_slug') else "",
                            token_id=upper.token_id_no,
                            side="BUY_NO",
                            pi_true=0.0,
                            market_price=1 - upper_ask,
                            ev=ev,
                            sigma=state.sigma.get(symbol, 0.0),
                            time_to_expiry_s=0.0,
                            confidence=min(ev / 0.10, 1.0),
                            event_id=upper.event_id,
                            condition_id=upper.condition_id if hasattr(upper, 'condition_id') else "",
                            strike=upper.strike,
                            window_start=window,
                        ))

                        log.info(
                            "relative_value_signal",
                            symbol=symbol,
                            lower_strike=lower.strike,
                            upper_strike=upper.strike,
                            lower_ask=lower_ask,
                            upper_ask=upper_ask,
                            ev=round(ev, 4),
                        )

        return signals

    def _taker_fee(self, p: float) -> float:
        return p * (1 - p) * self.fee_rate
