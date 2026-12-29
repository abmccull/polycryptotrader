"""Offline backtest runner tests using synthetic ticks only."""

from __future__ import annotations

import pytest

from polybot.config import Settings
from tests.backtest.report import generate_report
from tests.backtest.runner import BacktestRunner


@pytest.mark.asyncio
async def test_backtest_runner_records_trade_on_positive_ev() -> None:
    settings = Settings()
    runner = BacktestRunner(settings)
    window_start = 1_700_000_000
    ticks: list[dict[str, object]] = []
    price = 100_000.0
    for i in range(120):
        price *= 1.0001
        ticks.append(
            {
                "symbol": "BTC",
                "price": price,
                "timestamp_ms": (window_start + 60 + i) * 1000,
                "book_yes_ask": 0.20,
                "book_yes_bid": 0.19,
                "strike": 90_000.0,
                "window_start": window_start,
            }
        )

    results = await runner.run(ticks)
    assert results.trades
    report = generate_report(results)
    assert "POLYBOT BACKTEST REPORT" in report
    assert "Total Trades:" in report


@pytest.mark.asyncio
async def test_backtest_skips_ticks_without_book() -> None:
    runner = BacktestRunner(Settings())
    results = await runner.run(
        [{"symbol": "BTC", "price": 100_000.0, "timestamp_ms": 1_700_000_000_000}]
    )
    assert results.trades == []
