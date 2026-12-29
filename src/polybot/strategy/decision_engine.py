"""Decision engine: aggregates, deduplicates, and ranks signals."""

from __future__ import annotations

from polybot.config import Settings
from polybot.strategy.base import BaseStrategy, MarketState, Signal
from polybot.utils.logging import get_logger

logger = get_logger(__name__)


class DecisionEngine:
    """
    Aggregates signals from multiple strategies and produces ranked list.

    Responsibilities:
    - Collect signals from all registered strategies
    - Deduplicate by token_id (keep highest EV)
    - Filter by minimum EV threshold
    - Sort by EV descending
    """

    def __init__(
        self,
        settings: Settings,
        strategies: list[BaseStrategy] | None = None,
    ) -> None:
        """
        Initialize decision engine.

        Args:
            settings: Application settings
            strategies: List of strategies to run (optional)
        """
        self.settings = settings
        self.strategies = strategies or []
        self.min_ev = settings.strategy.min_ev

        logger.info(
            "decision_engine_initialized",
            num_strategies=len(self.strategies),
            min_ev=self.min_ev,
        )

    def add_strategy(self, strategy: BaseStrategy) -> None:
        """
        Register a new strategy.

        Args:
            strategy: Strategy instance to add
        """
        self.strategies.append(strategy)
        logger.info(
            "strategy_added",
            strategy_name=strategy.__class__.__name__,
            total_strategies=len(self.strategies),
        )

    def run_cycle(self, state: MarketState) -> list[Signal]:
        """
        Run a complete decision cycle.

        Steps:
        1. Collect signals from all strategies
        2. Deduplicate by token_id (keep highest EV)
        3. Filter by minimum EV
        4. Sort by EV descending

        Args:
            state: Current market state

        Returns:
            Ranked list of signals
        """
        # Step 1: Collect all signals
        all_signals = []
        for strategy in self.strategies:
            try:
                signals = strategy.evaluate(state)
                all_signals.extend(signals)
                logger.debug(
                    "strategy_evaluated",
                    strategy_name=strategy.__class__.__name__,
                    signals_generated=len(signals),
                )
            except Exception as e:
                logger.error(
                    "strategy_evaluation_error",
                    strategy_name=strategy.__class__.__name__,
                    error=str(e),
                    exc_info=True,
                )
                continue

        logger.debug(
            "signals_collected",
            total_signals=len(all_signals),
            num_strategies=len(self.strategies),
        )

        # Step 2: Deduplicate by token_id (keep highest EV)
        deduped_signals = self._deduplicate_signals(all_signals)

        logger.debug(
            "signals_deduplicated",
            original_count=len(all_signals),
            deduped_count=len(deduped_signals),
        )

        # Step 3: Filter by minimum EV
        filtered_signals = [
            signal for signal in deduped_signals if signal.ev >= self.min_ev
        ]

        logger.debug(
            "signals_filtered",
            deduped_count=len(deduped_signals),
            filtered_count=len(filtered_signals),
            min_ev=self.min_ev,
        )

        # Step 4: Sort by EV descending
        ranked_signals = sorted(
            filtered_signals,
            key=lambda s: s.ev,
            reverse=True,
        )

        logger.debug(
            "decision_cycle_complete",
            final_signal_count=len(ranked_signals),
            top_ev=ranked_signals[0].ev if ranked_signals else None,
        )

        return ranked_signals

    def _deduplicate_signals(self, signals: list[Signal]) -> list[Signal]:
        """
        Deduplicate signals by token_id, keeping highest EV signal.

        Args:
            signals: List of signals (may contain duplicates)

        Returns:
            Deduplicated list of signals
        """
        # Build map of token_id -> best signal
        token_map: dict[str, Signal] = {}

        for signal in signals:
            token_id = signal.token_id

            # If we haven't seen this token, add it
            if token_id not in token_map:
                token_map[token_id] = signal
                continue

            # If we've seen it, keep the higher EV signal
            existing = token_map[token_id]
            if signal.ev > existing.ev:
                logger.debug(
                    "replacing_duplicate_signal",
                    token_id=token_id,
                    old_ev=existing.ev,
                    new_ev=signal.ev,
                    old_strategy=existing.strategy_name,
                    new_strategy=signal.strategy_name,
                )
                token_map[token_id] = signal

        return list(token_map.values())
