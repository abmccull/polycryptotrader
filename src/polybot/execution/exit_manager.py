"""Automated position exit engine with 6 cascading rules."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from polybot.config import ExitConfig
from polybot.execution.order_types import OrderType
from polybot.storage.models import PositionState
from polybot.utils.logging import get_logger

log = get_logger("exit_manager")


@dataclass
class BookSnapshot:
    """Order book snapshot for a token."""

    token_id: str
    best_bid: float | None
    best_ask: float | None
    bid_depth: float
    ask_depth: float
    timestamp_ms: int


@dataclass
class ExitAction:
    """
    Represents a position exit action.

    Attributes:
        position_id: Position state ID
        token_id: Token ID to sell
        shares_to_sell: Number of shares to exit
        price: Limit price for the exit order
        order_type: Order type (FOK for urgent, GTC otherwise)
        reason: Human-readable exit reason
    """

    position_id: int
    token_id: str
    shares_to_sell: float
    price: float
    order_type: OrderType
    reason: str


class ExitManager:
    """
    Automated position exit engine implementing 6 cascading exit rules.

    Rules are evaluated in priority order (first match wins):
    1. House Money (100%+ gain) - Recover original investment
    2. Partial Take Profit (50%+ gain) - Take 50% off the table
    3. Break-Even Stop - Protect profits after 25% gain
    4. Trailing Stop - Follow price up, exit on pullback
    5. Urgency Exit - Exit uncertain positions near expiry
    6. Deep ITM Hold - Hold winning positions near expiry
    """

    def __init__(self, config: ExitConfig) -> None:
        """
        Initialize exit manager.

        Args:
            config: Exit configuration with thresholds and parameters
        """
        self.config = config
        log.info("exit_manager_initialized", config=config)

    async def evaluate_positions(
        self,
        open_positions: list[PositionState],
        books: dict[str, BookSnapshot],
        time_to_expiry_fn: Callable[[int], float],
    ) -> list[ExitAction]:
        """
        Evaluate all open positions and generate exit actions.

        Args:
            open_positions: List of open position states
            books: Dictionary of token_id -> BookSnapshot
            time_to_expiry_fn: Function that returns seconds to expiry given window_start

        Returns:
            List of exit actions to execute (one per position, if any)
        """
        if not self.config.enabled:
            return []

        actions: list[ExitAction] = []

        for position in open_positions:
            if position.shares_remaining <= 0:
                continue

            book = books.get(position.token_id)
            if not book or book.best_bid is None:
                log.debug(
                    "position_skipped_no_book",
                    position_id=position.id,
                    token_id=position.token_id,
                )
                continue

            current_bid = book.best_bid
            time_to_expiry = time_to_expiry_fn(position.window_start or 0)

            action = self._evaluate_single_position(
                position, current_bid, time_to_expiry
            )

            if action:
                actions.append(action)
                log.info(
                    "exit_action_generated",
                    position_id=position.id,
                    token_id=position.token_id,
                    reason=action.reason,
                    shares=action.shares_to_sell,
                    price=action.price,
                )

        return actions

    def _evaluate_single_position(
        self,
        position: PositionState,
        current_bid: float,
        time_to_expiry: float,
    ) -> ExitAction | None:
        """
        Evaluate a single position for exit (cascading rules).

        Rules are evaluated in priority order. First match wins.

        Args:
            position: Position state
            current_bid: Current best bid price
            time_to_expiry: Seconds until market expires

        Returns:
            ExitAction if exit criteria met, None otherwise
        """
        gain_ratio = current_bid / position.entry_price

        # Rule 1: House Money (100%+ gain) - HIGHEST PRIORITY
        if (
            gain_ratio >= self.config.house_money_threshold
            and not position.house_money_taken
        ):
            # Sell enough shares to recover original investment
            shares_to_sell = position.cost_basis / current_bid
            shares_to_sell = min(shares_to_sell, position.shares_remaining)

            return ExitAction(
                position_id=position.id,
                token_id=position.token_id,
                shares_to_sell=shares_to_sell,
                price=current_bid,
                order_type=OrderType.GTC,
                reason=f"house_money: gain={gain_ratio:.2f}x, recovering ${position.cost_basis:.2f}",
            )

        # Rule 2: Partial Take Profit (50%+ gain)
        if (
            gain_ratio >= self.config.take_profit_threshold
            and not position.profit_taken
        ):
            shares_to_sell = position.shares_remaining * self.config.take_profit_pct

            return ExitAction(
                position_id=position.id,
                token_id=position.token_id,
                shares_to_sell=shares_to_sell,
                price=current_bid,
                order_type=OrderType.GTC,
                reason=f"partial_take_profit: gain={gain_ratio:.2f}x, taking {self.config.take_profit_pct:.0%}",
            )

        # Rule 3: Break-Even Stop
        if position.breakeven_stop_active:
            # Fire when price drops to entry (with small buffer for fees)
            breakeven_price = position.entry_price * 1.01
            if current_bid <= breakeven_price:
                return ExitAction(
                    position_id=position.id,
                    token_id=position.token_id,
                    shares_to_sell=position.shares_remaining,
                    price=current_bid,
                    order_type=OrderType.FOK,
                    reason=f"breakeven_stop: bid={current_bid:.4f} <= entry={position.entry_price:.4f}",
                )

        # Rule 4: Trailing Stop
        # Only fire if still profitable (current_bid > entry_price)
        if current_bid > position.entry_price:
            is_late_regime = time_to_expiry <= self.config.late_regime_seconds
            stop_pct = (
                self.config.trailing_stop_late_pct
                if is_late_regime
                else self.config.trailing_stop_pct
            )
            fire_price = position.high_water_mark * (1 - stop_pct)

            if current_bid < fire_price:
                return ExitAction(
                    position_id=position.id,
                    token_id=position.token_id,
                    shares_to_sell=position.shares_remaining,
                    price=current_bid,
                    order_type=OrderType.FOK,
                    reason=f"trailing_stop: bid={current_bid:.4f} < fire={fire_price:.4f} (hwm={position.high_water_mark:.4f}, {stop_pct:.0%})",
                )

        # Rule 6: Deep ITM Hold (check BEFORE urgency exit to override it)
        if (
            current_bid >= self.config.deep_itm_threshold
            and time_to_expiry < self.config.urgency_exit_seconds
        ):
            # Do NOT sell - position is winning, let it expire ITM
            log.debug(
                "deep_itm_hold",
                position_id=position.id,
                bid=current_bid,
                time_to_expiry=time_to_expiry,
            )
            return None

        # Rule 5: Urgency Exit (last 2 min in uncertain zone)
        if (
            time_to_expiry < self.config.urgency_exit_seconds
            and current_bid > position.entry_price
            and self.config.urgency_zone_low < current_bid < self.config.urgency_zone_high
        ):
            return ExitAction(
                position_id=position.id,
                token_id=position.token_id,
                shares_to_sell=position.shares_remaining,
                price=current_bid,
                order_type=OrderType.FOK,
                reason=f"urgency_exit: {time_to_expiry:.0f}s left, bid={current_bid:.4f} in uncertain zone",
            )

        # No exit criteria met
        return None

    def update_high_water_marks(
        self,
        positions: list[PositionState],
        books: dict[str, BookSnapshot],
    ) -> list[PositionState]:
        """
        Update high water marks for all positions.

        Also arms breakeven stop if conditions are met.

        Args:
            positions: List of position states to update
            books: Dictionary of token_id -> BookSnapshot

        Returns:
            List of updated position states (mutated in-place)
        """
        for position in positions:
            book = books.get(position.token_id)
            if not book or book.best_bid is None:
                continue

            current_bid = book.best_bid

            # Update high water mark
            if current_bid > position.high_water_mark:
                old_hwm = position.high_water_mark
                position.high_water_mark = current_bid
                log.debug(
                    "hwm_updated",
                    position_id=position.id,
                    token_id=position.token_id,
                    old_hwm=old_hwm,
                    new_hwm=current_bid,
                )

            # Arm breakeven stop if HWM reaches threshold
            if not position.breakeven_stop_active:
                gain_ratio = position.high_water_mark / position.entry_price
                if gain_ratio >= self.config.breakeven_arm_threshold:
                    position.breakeven_stop_active = True
                    log.info(
                        "breakeven_stop_armed",
                        position_id=position.id,
                        token_id=position.token_id,
                        hwm=position.high_water_mark,
                        entry=position.entry_price,
                        gain_ratio=gain_ratio,
                    )

        return positions
