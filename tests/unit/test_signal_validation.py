"""Unit tests for Signal validation."""

from __future__ import annotations

import pytest

from polybot.strategy.base import Signal


def _base(**overrides: object) -> Signal:
    payload = {
        "strategy_name": "threshold",
        "symbol": "BTC",
        "market_slug": "btc-above-15m-1",
        "token_id": "tok",
        "side": "BUY_YES",
        "pi_true": 0.55,
        "market_price": 0.50,
        "ev": 0.03,
        "sigma": 0.4,
        "time_to_expiry_s": 120.0,
        "confidence": 0.4,
    }
    payload.update(overrides)
    return Signal(**payload)  # type: ignore[arg-type]


class TestSignalValidation:
    def test_accepts_valid_signal(self) -> None:
        signal = _base()
        assert signal.side == "BUY_YES"

    def test_rejects_invalid_side(self) -> None:
        with pytest.raises(ValueError, match="Invalid side"):
            _base(side="SELL_YES")

    def test_rejects_probability_outside_unit_interval(self) -> None:
        with pytest.raises(ValueError, match="Invalid pi_true"):
            _base(pi_true=1.2)
