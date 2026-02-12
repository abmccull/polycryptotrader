"""Strategy D: Latency arbitrage exploiting repricing lag.

Tracks staleness of Polymarket order book vs Binance spot. When Binance
moves >0.1% and the Polymarket book is >500ms stale, submit FOK orders
at the stale price before market makers reprice.
"""

from __future__ import annotations

import time

from polybot.strategy.base import BaseStrategy, MarketState, Signal
from polybot.utils.logging import get_logger

log = get_logger("strategy.latency_edge")


class LatencyEdgeStrategy(BaseStrategy):
    """FOK orders exploiting Polymarket repricing lag."""

    def __init__(
        self,
        min_move_pct: float = 0.001,  # 0.1% minimum spot move
        min_staleness_ms: float = 500,  # Book must be at least 500ms stale
        min_ev: float = 0.02,
        fee_rate: float = 0.0625,
    ) -> None:
        self.min_move_pct = min_move_pct
        self.min_staleness_ms = min_staleness_ms
        self.min_ev = min_ev
        self.fee_rate = fee_rate
        # Track previous spot prices for move detection
        self._prev_spot: dict[str, float] = {}
        self._book_update_ts: dict[str, float] = {}  # token_id -> last update ms

    def update_book_ts(self, token_id: str, ts_ms: float) -> None:
        """Record when a token's order book was last updated."""
        self._book_update_ts[token_id] = ts_ms

    def evaluate(self, state: MarketState) -> list[Signal]:
        signals: list[Signal] = []
        now_ms = time.time() * 1000

        for symbol, spot in state.spot_prices.items():
            prev = self._prev_spot.get(symbol)
            self._prev_spot[symbol] = spot

            if prev is None or prev == 0:
                continue

            # Calculate spot move
            move_pct = (spot - prev) / prev

            if abs(move_pct) < self.min_move_pct:
                continue

            # Look for stale Polymarket books on this symbol's markets
            for mkt in state.active_markets:
                if mkt.symbol != symbol:
                    continue

                # Check YES token staleness
                yes_ts = self._book_update_ts.get(mkt.token_id_yes, 0)
                staleness_ms = now_ms - yes_ts

                if staleness_ms < self.min_staleness_ms:
                    continue

                yes_book = state.books.get(mkt.token_id_yes)
                if not yes_book:
                    continue

                # Determine direction: spot moved up -> YES more likely -> buy YES at stale price
                if move_pct > 0 and yes_book.best_ask is not None:
                    stale_ask = yes_book.best_ask
                    fee = self._taker_fee(stale_ask)

                    # After the spot move, the "true" price should be higher
                    # Estimate EV as proportional to the move
                    estimated_shift = abs(move_pct) * 2  # Rough: 0.1% spot ~= 0.2% probability shift
                    ev = estimated_shift - fee

                    if ev > self.min_ev:
                        signals.append(Signal(
                            strategy_name="latency_edge",
                            symbol=symbol,
                            market_slug=getattr(mkt, 'market_slug', ''),
                            token_id=mkt.token_id_yes,
                            side="BUY_YES",
                            pi_true=0.0,  # Not model-based
                            market_price=stale_ask,
                            ev=ev,
                            sigma=state.sigma.get(symbol, 0.0),
                            time_to_expiry_s=0.0,
                            confidence=min(ev / 0.05, 1.0),
                            event_id=mkt.event_id,
                            strike=mkt.strike,
                            window_start=mkt.window_start,
                        ))
                        log.info(
                            "latency_edge_signal",
                            symbol=symbol,
                            direction="up",
                            move_pct=round(move_pct * 100, 3),
                            staleness_ms=round(staleness_ms),
                            stale_ask=stale_ask,
                            ev=round(ev, 4),
                        )

                elif move_pct < 0 and yes_book.best_bid is not None:
                    # Spot moved down -> YES less likely -> buy NO at stale price
                    no_book = state.books.get(mkt.token_id_no)
                    if not no_book or no_book.best_ask is None:
                        continue

                    stale_ask = no_book.best_ask
                    fee = self._taker_fee(stale_ask)
                    estimated_shift = abs(move_pct) * 2
                    ev = estimated_shift - fee

                    if ev > self.min_ev:
                        signals.append(Signal(
                            strategy_name="latency_edge",
                            symbol=symbol,
                            market_slug=getattr(mkt, 'market_slug', ''),
                            token_id=mkt.token_id_no,
                            side="BUY_NO",
                            pi_true=0.0,
                            market_price=stale_ask,
                            ev=ev,
                            sigma=state.sigma.get(symbol, 0.0),
                            time_to_expiry_s=0.0,
                            confidence=min(ev / 0.05, 1.0),
                            event_id=mkt.event_id,
                            strike=mkt.strike,
                            window_start=mkt.window_start,
                        ))
                        log.info(
                            "latency_edge_signal",
                            symbol=symbol,
                            direction="down",
                            move_pct=round(move_pct * 100, 3),
                            staleness_ms=round(staleness_ms),
                            stale_ask=stale_ask,
                            ev=round(ev, 4),
                        )

        return signals

    def _taker_fee(self, p: float) -> float:
        return p * (1 - p) * self.fee_rate
