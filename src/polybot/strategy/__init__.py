"""Strategy module: signal generation and decision making."""

from polybot.strategy.base import BaseStrategy, BookSnapshot, MarketState, Signal
from polybot.strategy.decision_engine import DecisionEngine
from polybot.strategy.sizing import (
    calculate_visible_depth,
    clamp_size,
    compute_kelly_size,
)
from polybot.strategy.threshold import ThresholdStrategy

__all__ = [
    "BaseStrategy",
    "BookSnapshot",
    "MarketState",
    "Signal",
    "DecisionEngine",
    "ThresholdStrategy",
    "compute_kelly_size",
    "clamp_size",
    "calculate_visible_depth",
]
