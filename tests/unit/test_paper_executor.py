"""Unit tests for paper execution accounting."""

from __future__ import annotations

import pytest

from polybot.config import Settings
from polybot.execution.order_types import OrderType
from polybot.execution.paper_executor import PaperExecutor


@pytest.mark.asyncio
async def test_paper_buy_uses_parabolic_fee() -> None:
    executor = PaperExecutor(Settings())
    result = await executor.execute_buy("tok", price=0.50, size=10.0, order_type=OrderType.GTC)
    expected_fee = 0.50 * 0.50 * 0.0625 * 10.0
    assert result["status"] == "FILLED"
    assert result["fee"] == pytest.approx(expected_fee)
    position = executor.get_position("tok")
    assert position is not None
    assert position["size"] == 10.0


@pytest.mark.asyncio
async def test_paper_sell_reduces_position() -> None:
    executor = PaperExecutor(Settings())
    await executor.execute_buy("tok", price=0.40, size=20.0)
    await executor.execute_sell("tok", price=0.55, size=20.0)
    assert executor.get_position("tok") is None
