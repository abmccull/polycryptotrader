"""Walk-forward backtesting engine.

Replays historical ticks through the full strategy pipeline,
simulates fills, and computes performance metrics.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from polybot.config import Settings
from polybot.models.fee_calculator import FeeCalculator
from polybot.models.garch import GarchEstimator
from polybot.models.probability import ProbabilityEngine
from polybot.utils.logging import get_logger

log = get_logger("backtest.runner")


@dataclass
class BacktestTrade:
    timestamp_ms: int
    symbol: str
    side: str
    entry_price: float
    size: float
    cost: float
    strategy: str
    pi_true: float
    market_price: float
    ev: float
    exit_price: float | None = None
    pnl: float | None = None
    settled: bool = False
    settled_correct: bool | None = None


@dataclass
class BacktestResults:
    trades: list[BacktestTrade] = field(default_factory=list)
    total_pnl: float = 0.0
    win_count: int = 0
    loss_count: int = 0
    total_fees: float = 0.0
    max_drawdown: float = 0.0
    peak_equity: float = 0.0

    @property
    def win_rate(self) -> float:
        total = self.win_count + self.loss_count
        return self.win_count / total if total > 0 else 0.0

    @property
    def sharpe_ratio(self) -> float:
        if not self.trades:
            return 0.0
        pnls = [t.pnl for t in self.trades if t.pnl is not None]
        if len(pnls) < 2:
            return 0.0
        import numpy as np
        arr = np.array(pnls)
        mean = arr.mean()
        std = arr.std()
        if std == 0:
            return 0.0
        # Annualize: ~96 fifteen-min windows per day, ~365 days
        return float(mean / std * (96 * 365) ** 0.5)


class BacktestRunner:
    """Replay ticks through strategy pipeline."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.probability = ProbabilityEngine()
        self.fee_calc = FeeCalculator(settings.fees.fee_rate, settings.fees.maker_rebate_rate)
        self.garch = GarchEstimator(
            window=settings.volatility.garch_window,
            vol_floor=settings.volatility.vol_floor,
        )

    async def run(self, ticks: list[dict[str, object]]) -> BacktestResults:
        """Run backtest over historical ticks.

        Each tick: {symbol, price, timestamp_ms, book_yes_ask, book_yes_bid, strike, window_start}
        """
        results = BacktestResults()
        results.peak_equity = self.settings.bankroll
        equity = self.settings.bankroll

        log.info("backtest_started", tick_count=len(ticks), bankroll=equity)

        returns: list[float] = []
        prev_price: dict[str, float] = {}

        for tick in ticks:
            symbol = str(tick["symbol"])
            price = float(str(tick["price"]))
            ts_ms = int(float(str(tick["timestamp_ms"])))

            # Compute returns for GARCH
            if symbol in prev_price and prev_price[symbol] > 0:
                ret = (price / prev_price[symbol]) - 1.0
                returns.append(ret)
            prev_price[symbol] = price

            # Fit GARCH periodically
            if len(returns) >= 100 and len(returns) % 60 == 0:
                sigma = self.garch.fit(returns[-self.settings.volatility.garch_window:])
            else:
                sigma = self.garch.get_sigma()

            # Skip if no book data
            if "book_yes_ask" not in tick or tick["book_yes_ask"] is None:
                continue

            strike = float(str(tick.get("strike", 0) or 0))
            window_start = int(float(str(tick.get("window_start", 0) or 0)))
            if strike <= 0 or window_start <= 0:
                continue

            seconds_left = (window_start + 900) - (ts_ms / 1000)
            if seconds_left <= 15:
                continue

            # Compute probability
            pi_true = self.probability.compute_probability(
                price, strike, sigma, seconds_left
            )

            market_ask = float(tick["book_yes_ask"])  # type: ignore[arg-type]
            fee = self.fee_calc.taker_fee(market_ask)
            ev = pi_true - market_ask - fee

            if ev > self.settings.strategy.min_ev:
                size = min(
                    self.settings.sizing.max_bet,
                    equity * self.settings.sizing.kelly_fraction * 0.25,
                )
                if size < self.settings.sizing.min_bet:
                    continue

                shares = size / market_ask
                trade = BacktestTrade(
                    timestamp_ms=ts_ms,
                    symbol=symbol,
                    side="BUY_YES",
                    entry_price=market_ask,
                    size=shares,
                    cost=size,
                    strategy="threshold",
                    pi_true=pi_true,
                    market_price=market_ask,
                    ev=ev,
                )

                # Simulate settlement
                settled_yes = price > strike
                trade.settled = True
                trade.settled_correct = settled_yes
                if settled_yes:
                    trade.exit_price = 1.0
                    trade.pnl = shares * 1.0 - size - fee * size
                    results.win_count += 1
                else:
                    trade.exit_price = 0.0
                    trade.pnl = -size
                    results.loss_count += 1

                results.trades.append(trade)
                results.total_pnl += trade.pnl
                results.total_fees += fee * size
                equity += trade.pnl

                if equity > results.peak_equity:
                    results.peak_equity = equity
                drawdown = (results.peak_equity - equity) / results.peak_equity if results.peak_equity > 0 else 0
                if drawdown > results.max_drawdown:
                    results.max_drawdown = drawdown

        log.info(
            "backtest_complete",
            trades=len(results.trades),
            pnl=round(results.total_pnl, 2),
            win_rate=round(results.win_rate, 3),
            max_drawdown=round(results.max_drawdown, 3),
        )
        return results
