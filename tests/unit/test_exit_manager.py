"""Unit tests for ExitManager cascading exit rules."""

from __future__ import annotations

import pytest

from polybot.config import ExitConfig
from polybot.execution.exit_manager import BookSnapshot, ExitManager
from polybot.execution.order_types import OrderType
from polybot.storage.models import PositionState


@pytest.fixture
def exit_config() -> ExitConfig:
    """Standard exit configuration for testing."""
    return ExitConfig(
        enabled=True,
        house_money_threshold=2.0,
        take_profit_threshold=1.5,
        take_profit_pct=0.50,
        breakeven_arm_threshold=1.25,
        trailing_stop_pct=0.15,
        trailing_stop_late_pct=0.08,
        late_regime_seconds=300,
        urgency_exit_seconds=120,
        urgency_zone_low=0.30,
        urgency_zone_high=0.70,
        deep_itm_threshold=0.85,
        exit_retry_wait_s=5,
    )


@pytest.fixture
def exit_manager(exit_config: ExitConfig) -> ExitManager:
    """Exit manager instance for testing."""
    return ExitManager(exit_config)


def create_position(
    position_id: int = 1,
    token_id: str = "test-token",
    entry_price: float = 0.50,
    shares_remaining: float = 100.0,
    cost_basis: float = 50.0,
    high_water_mark: float = 0.50,
    profit_taken: bool = False,
    house_money_taken: bool = False,
    breakeven_stop_active: bool = False,
) -> PositionState:
    """Helper to create a position with default values."""
    return PositionState(
        id=position_id,
        trade_id=1,
        token_id=token_id,
        symbol="BTC",
        side="YES",
        entry_price=entry_price,
        shares_remaining=shares_remaining,
        cost_basis=cost_basis,
        high_water_mark=high_water_mark,
        profit_taken=profit_taken,
        house_money_taken=house_money_taken,
        breakeven_stop_active=breakeven_stop_active,
        total_realized=0.0,
        market_slug="test-market",
        window_start=1739500000,
        is_open=True,
    )


def create_book(
    token_id: str = "test-token",
    best_bid: float = 0.50,
) -> BookSnapshot:
    """Helper to create a book snapshot."""
    return BookSnapshot(
        token_id=token_id,
        best_bid=best_bid,
        best_ask=best_bid + 0.01,
        bid_depth=1000.0,
        ask_depth=1000.0,
        timestamp_ms=1739500000000,
    )


def time_to_expiry_fn(window_start: int) -> float:
    """Mock time to expiry function - returns 600 seconds by default."""
    return 600.0


class TestExitManagerRules:
    """Test each exit rule in isolation."""

    @pytest.mark.asyncio
    async def test_rule1_house_money_exit(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 1: House money exit at 100%+ gain."""
        # Entry at 0.50, current bid at 1.00 = 2x gain
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            cost_basis=50.0,
            high_water_mark=1.00,
            house_money_taken=False,
        )
        book = create_book(best_bid=1.00)

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_to_expiry_fn
        )

        assert len(actions) == 1
        action = actions[0]
        assert "house_money" in action.reason
        assert action.order_type == OrderType.GTC
        # Should sell enough to recover cost basis: 50.0 / 1.00 = 50 shares
        assert abs(action.shares_to_sell - 50.0) < 0.01
        assert action.price == 1.00

    @pytest.mark.asyncio
    async def test_rule1_already_taken(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 1: Does not fire if house money already taken."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            cost_basis=50.0,
            high_water_mark=1.00,
            house_money_taken=True,
        )
        book = create_book(best_bid=1.00)

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_to_expiry_fn
        )

        # Should not fire house money exit again
        if actions:
            assert "house_money" not in actions[0].reason

    @pytest.mark.asyncio
    async def test_rule2_partial_take_profit(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 2: Partial take profit at 50%+ gain."""
        # Entry at 0.50, current bid at 0.75 = 1.5x gain
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            cost_basis=50.0,
            high_water_mark=0.75,
            profit_taken=False,
            house_money_taken=False,
        )
        book = create_book(best_bid=0.75)

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_to_expiry_fn
        )

        assert len(actions) == 1
        action = actions[0]
        assert "partial_take_profit" in action.reason
        assert action.order_type == OrderType.GTC
        # Should sell 50% of position
        assert abs(action.shares_to_sell - 50.0) < 0.01
        assert action.price == 0.75

    @pytest.mark.asyncio
    async def test_rule2_already_taken(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 2: Does not fire if profit already taken."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.75,
            profit_taken=True,
        )
        book = create_book(best_bid=0.75)

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_to_expiry_fn
        )

        if actions:
            assert "partial_take_profit" not in actions[0].reason

    @pytest.mark.asyncio
    async def test_rule3_breakeven_stop_arms_at_25_percent(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 3: Break-even stop arms at 25% gain."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.50,
            breakeven_stop_active=False,
        )
        book = create_book(best_bid=0.625)  # 1.25x gain

        # Update high water marks to arm the stop
        exit_manager.update_high_water_marks([position], {"test-token": book})

        assert position.breakeven_stop_active is True
        assert position.high_water_mark == 0.625

    @pytest.mark.asyncio
    async def test_rule3_breakeven_stop_fires(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 3: Break-even stop fires when price drops to entry."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.70,
            breakeven_stop_active=True,
        )
        # Price drops back to entry level
        book = create_book(best_bid=0.50)

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_to_expiry_fn
        )

        assert len(actions) == 1
        action = actions[0]
        assert "breakeven_stop" in action.reason
        assert action.order_type == OrderType.FOK
        assert action.shares_to_sell == 100.0

    @pytest.mark.asyncio
    async def test_rule4_trailing_stop_normal(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 4: Trailing stop at 15% from HWM (normal regime)."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.70,
            breakeven_stop_active=False,
        )
        # Current bid = 0.70 * (1 - 0.15) = 0.595, so bid at 0.59 should fire
        book = create_book(best_bid=0.59)

        def time_fn(window_start: int) -> float:
            return 400.0  # Normal regime (> 300s)

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_fn
        )

        assert len(actions) == 1
        action = actions[0]
        assert "trailing_stop" in action.reason
        assert action.order_type == OrderType.FOK
        assert action.shares_to_sell == 100.0

    @pytest.mark.asyncio
    async def test_rule4_trailing_stop_late(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 4: Trailing stop at 8% from HWM (late regime)."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.70,
            breakeven_stop_active=False,
        )
        # Late regime: 0.70 * (1 - 0.08) = 0.644, so bid at 0.64 should fire
        book = create_book(best_bid=0.64)

        def time_fn(window_start: int) -> float:
            return 250.0  # Late regime (<= 300s)

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_fn
        )

        assert len(actions) == 1
        action = actions[0]
        assert "trailing_stop" in action.reason
        assert action.order_type == OrderType.FOK

    @pytest.mark.asyncio
    async def test_rule4_trailing_stop_requires_profitable(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 4: Trailing stop does NOT fire when position is at a loss."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.70,
            breakeven_stop_active=False,
        )
        # Current bid below entry = at a loss
        book = create_book(best_bid=0.45)

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_to_expiry_fn
        )

        # Trailing stop should NOT fire because position is losing
        if actions:
            assert "trailing_stop" not in actions[0].reason

    @pytest.mark.asyncio
    async def test_rule5_urgency_exit(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 5: Urgency exit in last 2 min in uncertain zone."""
        # Set HWM = bid so trailing stop doesn't fire first
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.55,
        )
        # Bid at 0.55 = uncertain zone (0.30 < bid < 0.70)
        book = create_book(best_bid=0.55)

        def time_fn(window_start: int) -> float:
            return 100.0  # Last 2 minutes (< 120s)

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_fn
        )

        assert len(actions) == 1
        action = actions[0]
        assert "urgency_exit" in action.reason
        assert action.order_type == OrderType.FOK
        assert action.shares_to_sell == 100.0

    @pytest.mark.asyncio
    async def test_rule6_deep_itm_hold(
        self, exit_manager: ExitManager
    ) -> None:
        """Test Rule 6: Deep ITM hold - does NOT sell at 0.85+ near expiry."""
        # Set profit_taken=True and house_money_taken=True so Rules 1-2 don't fire
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.90,
            profit_taken=True,
            house_money_taken=True,
        )
        # Bid at 0.88 = deep ITM
        book = create_book(best_bid=0.88)

        def time_fn(window_start: int) -> float:
            return 90.0  # Near expiry

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_fn
        )

        # Should NOT exit - deep ITM hold overrides urgency exit
        assert len(actions) == 0

    @pytest.mark.asyncio
    async def test_priority_house_money_beats_take_profit(
        self, exit_manager: ExitManager
    ) -> None:
        """Test priority: House money (100%+) beats partial take profit."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            cost_basis=50.0,
            high_water_mark=1.00,
            profit_taken=False,
            house_money_taken=False,
        )
        book = create_book(best_bid=1.00)  # Meets both thresholds

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_to_expiry_fn
        )

        assert len(actions) == 1
        # Should be house money, not take profit
        assert "house_money" in actions[0].reason

    @pytest.mark.asyncio
    async def test_no_exit_when_losing(
        self, exit_manager: ExitManager
    ) -> None:
        """Test: No exit when position is at a loss (no rules fire)."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.55,
        )
        # Current bid below entry
        book = create_book(best_bid=0.40)

        actions = await exit_manager.evaluate_positions(
            [position], {"test-token": book}, time_to_expiry_fn
        )

        # No exit rules should fire
        assert len(actions) == 0

    @pytest.mark.asyncio
    async def test_no_exit_when_disabled(
        self, exit_config: ExitConfig
    ) -> None:
        """Test: No exits when exit management is disabled."""
        config = ExitConfig(enabled=False)
        manager = ExitManager(config)

        position = create_position(entry_price=0.50, high_water_mark=1.00)
        book = create_book(best_bid=1.00)

        actions = await manager.evaluate_positions(
            [position], {"test-token": book}, time_to_expiry_fn
        )

        assert len(actions) == 0

    @pytest.mark.asyncio
    async def test_multiple_positions_one_action_each(
        self, exit_manager: ExitManager
    ) -> None:
        """Test: Multiple positions can generate multiple exit actions."""
        position1 = create_position(
            position_id=1,
            token_id="token-1",
            entry_price=0.50,
            cost_basis=50.0,
            shares_remaining=100.0,
            high_water_mark=1.00,
            house_money_taken=False,
        )
        position2 = create_position(
            position_id=2,
            token_id="token-2",
            entry_price=0.40,
            cost_basis=40.0,
            shares_remaining=100.0,
            high_water_mark=0.61,
            profit_taken=False,
        )

        books = {
            "token-1": create_book(token_id="token-1", best_bid=1.00),  # 2x gain
            "token-2": create_book(token_id="token-2", best_bid=0.61),  # 1.525x gain
        }

        actions = await exit_manager.evaluate_positions(
            [position1, position2], books, time_to_expiry_fn
        )

        assert len(actions) == 2
        # Position 1 should have house money exit
        action1 = next(a for a in actions if a.position_id == 1)
        assert "house_money" in action1.reason

        # Position 2 should have partial take profit
        action2 = next(a for a in actions if a.position_id == 2)
        assert "partial_take_profit" in action2.reason

    @pytest.mark.asyncio
    async def test_hwm_update(
        self, exit_manager: ExitManager
    ) -> None:
        """Test: High water mark updates correctly."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.60,
        )
        book = create_book(best_bid=0.75)

        exit_manager.update_high_water_marks([position], {"test-token": book})

        assert position.high_water_mark == 0.75

    @pytest.mark.asyncio
    async def test_hwm_does_not_decrease(
        self, exit_manager: ExitManager
    ) -> None:
        """Test: High water mark does not decrease."""
        position = create_position(
            entry_price=0.50,
            shares_remaining=100.0,
            high_water_mark=0.80,
        )
        book = create_book(best_bid=0.70)

        exit_manager.update_high_water_marks([position], {"test-token": book})

        # HWM should remain at 0.80
        assert position.high_water_mark == 0.80
