"""Integration tests for execution module."""

from __future__ import annotations

import pytest

from polybot.config import Settings, load_settings
from polybot.execution.executor import LiveExecutor
from polybot.execution.order_types import OrderType
from polybot.execution.paper_executor import PaperExecutor


@pytest.fixture
def settings() -> Settings:
    """Load test settings."""
    return load_settings()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_paper_executor_buy_sell(settings: Settings) -> None:
    """Test paper executor buy and sell operations."""
    executor = PaperExecutor(settings)

    # Test buy
    buy_result = await executor.execute_buy(
        token_id="test-token",
        price=0.55,
        size=100.0,
        order_type=OrderType.GTC,
    )

    assert buy_result["status"] == "FILLED"
    assert buy_result["fillPrice"] == 0.55
    assert buy_result["size"] == 100.0
    assert "PAPER-" in buy_result["order_id"]

    # Verify position tracking
    position = executor.get_position("test-token")
    assert position is not None
    assert position["size"] == 100.0

    # Test sell
    sell_result = await executor.execute_sell(
        token_id="test-token",
        price=0.65,
        size=50.0,
        order_type=OrderType.GTC,
    )

    assert sell_result["status"] == "FILLED"
    assert sell_result["fillPrice"] == 0.65
    assert sell_result["size"] == 50.0

    # Verify position updated
    position = executor.get_position("test-token")
    assert position is not None
    assert position["size"] == 50.0


@pytest.mark.integration
@pytest.mark.skip(reason="Requires live API credentials")
async def test_live_executor_initialization(settings: Settings) -> None:
    """Test live executor client initialization."""
    if settings.is_paper:
        pytest.skip("Test requires live mode configuration")

    executor = LiveExecutor(settings)
    executor.init_client()

    assert executor.client is not None


@pytest.mark.integration
@pytest.mark.skip(reason="Requires live API credentials")
async def test_live_executor_get_order_book(settings: Settings) -> None:
    """Test fetching order book from live API."""
    if settings.is_paper:
        pytest.skip("Test requires live mode configuration")

    executor = LiveExecutor(settings)
    executor.init_client()

    # Use a known token_id for testing
    # token_id = "..."
    # book = executor.get_order_book(token_id)
    # assert book is not None
