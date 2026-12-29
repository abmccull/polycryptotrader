"""Main orchestrator: async gather of all concurrent tasks."""

from __future__ import annotations

import asyncio
import signal
import time

from sqlalchemy import select

from polybot.config import Settings, live_orders_allowed
from polybot.execution.executor import LiveExecutor
from polybot.execution.exit_manager import BookSnapshot as ExitBookSnapshot
from polybot.execution.exit_manager import ExitManager
from polybot.execution.paper_executor import PaperExecutor
from polybot.execution.redeemer import Redeemer
from polybot.ingestion.binance_ws import BinanceWSClient
from polybot.ingestion.gamma_client import GammaClient
from polybot.ingestion.polymarket_user_ws import PolymarketUserWS
from polybot.ingestion.polymarket_ws import PolymarketMarketWS
from polybot.ingestion.price_buffer import PriceBuffer
from polybot.market_sync.discovery import MarketDiscovery
from polybot.market_sync.market_registry import MarketRegistry, MarketState
from polybot.market_sync.slug_generator import time_to_expiry_s
from polybot.models.garch import GarchEstimator
from polybot.models.probability import ProbabilityEngine
from polybot.risk.kill_switch import KillSwitch
from polybot.risk.portfolio import Portfolio
from polybot.risk.settlement_buffer import SettlementBuffer
from polybot.storage.database import close_db, get_session, init_db
from polybot.storage.models import PositionState, Trade
from polybot.storage.tick_store import TickStore
from polybot.storage.trade_logger import (
    create_position_state,
    record_trade,
    update_position_state,
)
from polybot.strategy.base import BookSnapshot, Signal
from polybot.strategy.base import MarketState as StrategyMarketState
from polybot.strategy.decision_engine import DecisionEngine
from polybot.strategy.sizing import calculate_visible_depth, clamp_size, compute_kelly_size
from polybot.strategy.threshold import ThresholdStrategy
from polybot.utils.logging import get_logger

log = get_logger("app")


class PolybotApp:
    """Main application: coordinates all subsystems via asyncio.gather.

    Runs 10 concurrent tasks:
    1. _main_loop          -- 100ms: kill switch -> exits -> strategy -> size -> execute
    2. _binance_ws_loop    -- Binance trade stream
    3. _polymarket_ws_loop -- Polymarket L2 book updates
    4. _user_ws_loop       -- Polymarket fill confirmations
    5. _market_discovery_loop -- Scan Gamma API for new 15-min markets
    6. _garch_refit_loop   -- Re-estimate GARCH volatility
    7. _heartbeat_loop     -- Health logging
    8. _redemption_loop    -- Redeem settled winning positions
    9. _tick_persist_loop  -- Flush tick buffer to DB
    10. _position_monitor_loop -- Update HWM for all open positions
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._running = False
        self._start_time = 0.0

        # -- Data layer --
        self.price_buffers: dict[str, PriceBuffer] = {}
        for sym in settings.binance.symbols:
            canonical = sym.replace("usdt", "").upper()
            self.price_buffers[canonical] = PriceBuffer(maxlen=10_000)
        self.market_registry = MarketRegistry()

        # -- Ingestion --
        self.binance_ws = BinanceWSClient(
            symbols=list(settings.binance.symbols),
            buffers=self.price_buffers,
            on_tick=self._on_binance_tick,
        )
        self.polymarket_ws = PolymarketMarketWS(
            on_book_update=self._on_book_update,
        )
        self.user_ws: PolymarketUserWS | None = None
        if settings.poly_api_key:
            self.user_ws = PolymarketUserWS(
                api_key=settings.poly_api_key,
                api_secret=settings.poly_api_secret,
                api_passphrase=settings.poly_api_passphrase,
                on_fill=self._on_fill,
            )

        # -- Market discovery --
        self.gamma_client = GammaClient(settings)
        self.discovery = MarketDiscovery(
            gamma_client=self.gamma_client,
            registry=self.market_registry,
        )

        # -- Models --
        self.probability = ProbabilityEngine()
        self.garch: dict[str, GarchEstimator] = {}
        for sym in settings.binance.symbols:
            canonical = sym.replace("usdt", "").upper()
            self.garch[canonical] = GarchEstimator(
                window=settings.volatility.garch_window,
                vol_floor=settings.volatility.vol_floor,
            )

        # -- Strategy --
        self.threshold = ThresholdStrategy(settings, self.probability)
        self.decision_engine = DecisionEngine(settings, [self.threshold])

        # -- Risk --
        self.kill_switch = KillSwitch(settings)
        self.portfolio = Portfolio(settings)
        self.settlement_buffer = SettlementBuffer(buffer_s=settings.risk.settlement_buffer_s)

        # -- Execution --
        self.exit_manager = ExitManager(settings.exits)
        self.executor = PaperExecutor(settings)  # Start in paper mode
        self.redeemer = Redeemer(settings)

        # If live mode, we'll init the live executor in start()
        self._live_executor: LiveExecutor | None = None

        # -- Internal state --
        self._books: dict[str, BookSnapshot] = {}  # token_id -> strategy BookSnapshot
        self._spot_prices: dict[str, float] = {}   # "BTC" -> price
        self._tick_queue: list[tuple[str, str, float, float | None, int]] = []

    async def start(self) -> None:
        """Initialize subsystems and start all concurrent loops."""
        log.info("initializing", mode=self.settings.mode)

        await init_db(self.settings)
        self._running = True
        self._start_time = time.monotonic()

        # Live order placement is opt-in and fails closed. Default is paper/research.
        if not self.settings.is_paper:
            if not live_orders_allowed():
                raise RuntimeError(
                    "Live mode is disabled. Use POLYBOT_MODE=paper for research. "
                    "Set POLYBOT_ALLOW_LIVE=true only after an explicit review."
                )
            self._live_executor = LiveExecutor(self.settings)
            self._live_executor.init_client()
            self.redeemer.init_client()
            log.info("live_executor_initialized")

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self._handle_signal)

        log.info(
            "startup_complete",
            mode=self.settings.mode,
            bankroll=self.settings.bankroll,
            strategies_enabled=self.settings.strategy.strategies_enabled,
        )

        try:
            tasks = [
                self._main_loop(),
                self._binance_ws_loop(),
                self._polymarket_ws_loop(),
                self._market_discovery_loop(),
                self._garch_refit_loop(),
                self._heartbeat_loop(),
                self._redemption_loop(),
                self._tick_persist_loop(),
                self._position_monitor_loop(),
            ]
            if self.user_ws:
                tasks.append(self._user_ws_loop())

            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            log.info("loops_cancelled")
        finally:
            await self._shutdown()

    # ── Signal handlers / callbacks ────────────────────────────────

    def _handle_signal(self) -> None:
        log.info("signal_received")
        self._running = False
        for task in asyncio.all_tasks():
            if task is not asyncio.current_task():
                task.cancel()

    def _on_binance_tick(self, symbol: str, price: float, timestamp_ms: int) -> None:
        """Callback from Binance WS on every trade."""
        canonical = symbol.replace("USDT", "").upper()
        self._spot_prices[canonical] = price
        self.kill_switch.update_binance_ts(timestamp_ms)

        # Queue tick for persistence
        self._tick_queue.append(("binance", canonical, price, None, timestamp_ms))

        # Recursive GARCH update using the previous tick for this symbol
        garch = self.garch.get(canonical)
        buf = self.price_buffers.get(canonical)
        if garch and garch.alpha != 0 and buf is not None:
            prices = buf.get_prices(2)
            if len(prices) == 2 and prices[0] > 0:
                ret = (prices[1] / prices[0]) - 1.0
                garch.recursive_update(ret)

    def _on_book_update(
        self,
        token_id: str,
        bids: list[tuple[float, float]],
        asks: list[tuple[float, float]],
    ) -> None:
        """Callback from Polymarket WS on L2 book update."""
        now = time.time()
        self.kill_switch.update_polymarket_ts(int(now * 1000))

        best_bid = bids[0][0] if bids else 0.0
        best_ask = asks[0][0] if asks else 1.0

        # Update strategy book snapshot
        self._books[token_id] = BookSnapshot(
            bids=bids,
            asks=asks,
            best_bid=best_bid,
            best_ask=best_ask,
            timestamp=now,
        )

        # Update market registry
        self.market_registry.update_book(token_id, bid=best_bid, ask=best_ask)

    def _on_fill(
        self,
        order_id: str,
        status: str,
        fill_price: float | None,
        fill_size: float | None,
    ) -> None:
        """Callback from Polymarket user WS on order fill."""
        log.info(
            "fill_received",
            order_id=order_id,
            status=status,
            fill_price=fill_price,
            fill_size=fill_size,
        )

    # ── Concurrent loops ───────────────────────────────────────────

    async def _main_loop(self) -> None:
        """100ms trading cycle: kill switch -> exits -> strategy -> size -> execute."""
        interval = self.settings.timing.main_loop_ms / 1000.0
        log.info("main_loop_started", interval_ms=self.settings.timing.main_loop_ms)

        while self._running:
            try:
                cycle_start = time.monotonic()

                # 1. Kill switch check
                safe, reason = self.kill_switch.check()
                if not safe:
                    log.debug("trading_halted", reason=reason)
                    await asyncio.sleep(interval)
                    continue

                # 2. Build market state snapshot
                active_markets = [
                    m for m in self.market_registry.get_active()
                    if m.state == MarketState.ACTIVE
                ]
                sigmas = {sym: g.get_sigma() for sym, g in self.garch.items()}
                state = StrategyMarketState(
                    spot_prices=dict(self._spot_prices),
                    books=dict(self._books),
                    active_markets=active_markets,
                    sigma=sigmas,
                    timestamp=time.time(),
                )

                # 3. Evaluate exits BEFORE new entries
                await self._evaluate_exits(state)

                # 4. Run decision engine for new entry signals
                signals = self.decision_engine.run_cycle(state)

                # 5. For each signal: size -> risk gate -> execute
                for sig in signals:
                    await self._process_signal(sig, state)

                # Sleep remainder of 100ms cycle
                elapsed = time.monotonic() - cycle_start
                sleep_time = max(0, interval - elapsed)
                if sleep_time > 0:
                    await asyncio.sleep(sleep_time)

            except asyncio.CancelledError:
                return
            except Exception as e:
                log.error("main_loop_error", error=str(e), exc_info=True)
                await asyncio.sleep(interval)

    async def _evaluate_exits(self, state: StrategyMarketState) -> None:
        """Evaluate open positions for exit actions."""
        try:
            # Query open positions from DB
            async with await get_session() as session:
                result = await session.execute(
                    select(PositionState).where(PositionState.is_open.is_(True))
                )
                open_positions = list(result.scalars().all())

            if not open_positions:
                return

            # Build exit book snapshots
            exit_books: dict[str, ExitBookSnapshot] = {}
            for pos in open_positions:
                book = self._books.get(pos.token_id)
                if book:
                    exit_books[pos.token_id] = ExitBookSnapshot(
                        token_id=pos.token_id,
                        best_bid=book.best_bid,
                        best_ask=book.best_ask,
                        bid_depth=sum(s for _, s in book.bids[:3]),
                        ask_depth=sum(s for _, s in book.asks[:3]),
                        timestamp_ms=int(book.timestamp * 1000),
                    )

            # Evaluate
            actions = await self.exit_manager.evaluate_positions(
                open_positions=open_positions,
                books=exit_books,
                time_to_expiry_fn=lambda ws: time_to_expiry_s(ws),
            )

            # Execute exit actions
            for action in actions:
                try:
                    executor = self._live_executor or self.executor
                    sell_result = await executor.execute_sell(
                        token_id=action.token_id,
                        price=action.price,
                        size=action.shares_to_sell,
                        order_type=action.order_type,
                    )

                    # Record exit trade
                    trade = Trade(
                        symbol="",
                        market_slug="",
                        event_id="",
                        token_id=action.token_id,
                        action="SELL",
                        side="YES",
                        price=action.price,
                        size=action.shares_to_sell,
                        cost=action.price * action.shares_to_sell,
                        order_id=sell_result.get("order_id"),
                        order_status=sell_result.get("status", "FILLED"),
                        exit_reason=action.reason,
                        strategy_name="exit_manager",
                    )
                    await record_trade(trade)

                    # Update position state
                    async with await get_session() as session:
                        r = await session.execute(
                            select(PositionState).where(PositionState.id == action.position_id)
                        )
                        stored = r.scalar_one_or_none()
                        if stored:
                            stored.shares_remaining -= action.shares_to_sell
                            realized = action.price * action.shares_to_sell
                            stored.total_realized += realized
                            stored.cost_basis -= min(stored.cost_basis, realized)

                            if "house_money" in action.reason:
                                stored.house_money_taken = True
                            elif "partial_take_profit" in action.reason:
                                stored.profit_taken = True

                            if stored.shares_remaining <= 0:
                                stored.is_open = False

                            await session.merge(stored)
                            await session.commit()

                    log.info(
                        "exit_executed",
                        token_id=action.token_id,
                        reason=action.reason,
                        shares=action.shares_to_sell,
                        price=action.price,
                    )
                except Exception as e:
                    log.error("exit_execution_error", error=str(e), exc_info=True)

        except Exception as e:
            log.error("evaluate_exits_error", error=str(e), exc_info=True)

    async def _process_signal(self, sig: Signal, state: StrategyMarketState) -> None:
        """Size, risk-gate, and execute a single entry signal."""
        try:
            # Settlement buffer check
            tte = time_to_expiry_s(sig.window_start)
            if self.settlement_buffer.should_block(tte):
                log.debug("signal_blocked_settlement_buffer", token_id=sig.token_id, tte=tte)
                return

            # Compute size
            bankroll = self.portfolio.get_value()
            raw_size = compute_kelly_size(
                pi_true=sig.pi_true,
                market_price=sig.market_price,
                fee_rate=self.settings.fees.fee_rate,
                bankroll=bankroll,
                kelly_fraction=self.settings.sizing.kelly_fraction,
            )

            # Clamp size
            book = self._books.get(sig.token_id)
            visible_depth = calculate_visible_depth(book, sig.side) if book else 0.0
            size = clamp_size(
                size=raw_size,
                min_bet=self.settings.sizing.min_bet,
                max_bet=self.settings.sizing.max_bet,
                visible_depth=visible_depth,
                liquidity_cap=self.settings.sizing.liquidity_cap,
            )
            if size <= 0:
                return

            # Portfolio risk gate
            allowed, reason = self.portfolio.can_trade(sig.event_id, size)
            if not allowed:
                log.debug("signal_blocked_portfolio", reason=reason, token_id=sig.token_id)
                return

            # Execute
            shares = size / sig.market_price
            executor = self._live_executor or self.executor
            result = await executor.execute_buy(
                token_id=sig.token_id,
                price=sig.market_price,
                size=shares,
                side="BUY",
            )

            # Record trade
            trade = Trade(
                symbol=sig.symbol,
                market_slug=sig.market_slug,
                event_id=sig.event_id,
                condition_id=sig.condition_id,
                token_id=sig.token_id,
                strike=sig.strike,
                window_start=sig.window_start,
                action="BUY",
                side=sig.side.replace("BUY_", ""),
                price=sig.market_price,
                size=shares,
                cost=size,
                order_id=result.get("order_id"),
                order_status=result.get("status", "PAPER"),
                strategy_name=sig.strategy_name,
                pi_true=sig.pi_true,
                market_price=sig.market_price,
                ev=sig.ev,
                sigma=sig.sigma,
                confidence=sig.confidence,
            )
            saved = await record_trade(trade)

            # Create position state for exit management
            pos = PositionState(
                trade_id=saved.id,
                token_id=sig.token_id,
                symbol=sig.symbol,
                side=sig.side.replace("BUY_", ""),
                entry_price=sig.market_price,
                shares_remaining=shares,
                cost_basis=size,
                high_water_mark=sig.market_price,
                market_slug=sig.market_slug,
                window_start=sig.window_start,
            )
            await create_position_state(pos)

            # Update portfolio exposure
            self.portfolio.add_market_exposure(sig.event_id, size)

            log.info(
                "trade_executed",
                strategy=sig.strategy_name,
                symbol=sig.symbol,
                side=sig.side,
                price=sig.market_price,
                size=round(shares, 2),
                cost=round(size, 2),
                ev=round(sig.ev, 4),
            )

        except Exception as e:
            log.error("process_signal_error", error=str(e), token_id=sig.token_id, exc_info=True)

    async def _binance_ws_loop(self) -> None:
        """Run Binance WebSocket client."""
        log.info("binance_ws_loop_started")
        try:
            await self.binance_ws.run()
        except asyncio.CancelledError:
            await self.binance_ws.close()

    async def _polymarket_ws_loop(self) -> None:
        """Run Polymarket market data WebSocket."""
        log.info("polymarket_ws_loop_started")
        try:
            await self.polymarket_ws.run()
        except asyncio.CancelledError:
            await self.polymarket_ws.close()

    async def _user_ws_loop(self) -> None:
        """Run Polymarket user (auth'd) WebSocket."""
        if not self.user_ws:
            return
        log.info("user_ws_loop_started")
        try:
            await self.user_ws.run()
        except asyncio.CancelledError:
            await self.user_ws.close()

    async def _market_discovery_loop(self) -> None:
        """Periodically scan for new 15-minute markets."""
        interval = self.settings.timing.market_scan_s
        log.info("market_discovery_loop_started", interval_s=interval)
        while self._running:
            try:
                new_count = await self.discovery.scan()

                # Subscribe to order books for newly discovered markets
                active = self.market_registry.get_active()
                token_ids = []
                for m in active:
                    token_ids.extend([m.token_id_yes, m.token_id_no])
                if token_ids:
                    await self.polymarket_ws.subscribe(token_ids)

                log.info(
                    "market_scan_complete",
                    new_markets=new_count,
                    total_active=self.market_registry.count,
                )
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                return
            except Exception as e:
                log.error("market_discovery_error", error=str(e), exc_info=True)
                await asyncio.sleep(interval)

    async def _garch_refit_loop(self) -> None:
        """Re-estimate GARCH volatility periodically."""
        interval = self.settings.timing.garch_refit_s
        log.info("garch_refit_loop_started", interval_s=interval)
        while self._running:
            try:
                await asyncio.sleep(interval)
                for symbol, estimator in self.garch.items():
                    buf = self.price_buffers.get(symbol)
                    returns = (
                        buf.get_returns(self.settings.volatility.garch_window) if buf else []
                    )
                    if len(returns) >= 100:
                        sigma = estimator.fit(returns)
                        log.info("garch_refit", symbol=symbol, sigma=round(sigma, 6))
            except asyncio.CancelledError:
                return
            except Exception as e:
                log.error("garch_refit_error", error=str(e), exc_info=True)

    async def _heartbeat_loop(self) -> None:
        """Log health status periodically."""
        while self._running:
            try:
                uptime = int(time.monotonic() - self._start_time)
                safe, reason = self.kill_switch.check()
                log.info(
                    "heartbeat",
                    mode=self.settings.mode,
                    uptime_s=uptime,
                    active_markets=self.market_registry.count,
                    spot_prices={k: round(v, 2) for k, v in self._spot_prices.items()},
                    sigmas={k: round(g.get_sigma(), 6) for k, g in self.garch.items()},
                    kill_switch_safe=safe,
                    portfolio_value=round(self.portfolio.get_value(), 2),
                )
                await asyncio.sleep(self.settings.timing.heartbeat_s)
            except asyncio.CancelledError:
                return

    async def _redemption_loop(self) -> None:
        """Auto-redeem settled winning positions."""
        interval = self.settings.timing.redemption_s
        log.info("redemption_loop_started", interval_s=interval)
        while self._running:
            try:
                await asyncio.sleep(interval)
                if self._live_executor:
                    result = await self.redeemer.check_and_redeem()
                    if result.redeemed_count > 0:
                        log.info(
                            "redemptions_processed",
                            redeemed=result.redeemed_count,
                            value=result.total_value_redeemed,
                        )
            except asyncio.CancelledError:
                return
            except Exception as e:
                log.error("redemption_error", error=str(e), exc_info=True)

    async def _tick_persist_loop(self) -> None:
        """Flush queued tick data to DB."""
        interval = self.settings.timing.tick_persist_s
        log.info("tick_persist_loop_started", interval_s=interval)
        while self._running:
            try:
                await asyncio.sleep(interval)
                if self._tick_queue:
                    batch = self._tick_queue[:]
                    self._tick_queue.clear()

                    store = TickStore()
                    count = await store.flush(batch)
                    log.debug("ticks_persisted", count=count)
            except asyncio.CancelledError:
                return
            except Exception as e:
                log.error("tick_persist_error", error=str(e), exc_info=True)

    async def _position_monitor_loop(self) -> None:
        """Update high water marks for all open positions (100ms)."""
        interval = self.settings.timing.main_loop_ms / 1000.0
        log.info("position_monitor_started")
        while self._running:
            try:
                # Query open positions
                async with await get_session() as session:
                    result = await session.execute(
                        select(PositionState).where(PositionState.is_open.is_(True))
                    )
                    open_positions = list(result.scalars().all())

                if open_positions:
                    # Build exit book snapshots for HWM updates
                    exit_books: dict[str, ExitBookSnapshot] = {}
                    for pos in open_positions:
                        book = self._books.get(pos.token_id)
                        if book:
                            exit_books[pos.token_id] = ExitBookSnapshot(
                                token_id=pos.token_id,
                                best_bid=book.best_bid,
                                best_ask=book.best_ask,
                                bid_depth=0.0,
                                ask_depth=0.0,
                                timestamp_ms=int(book.timestamp * 1000),
                            )

                    updated = self.exit_manager.update_high_water_marks(
                        open_positions, exit_books
                    )

                    # Persist HWM updates
                    for pos in updated:
                        await update_position_state(pos)

                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                return
            except Exception as e:
                log.error("position_monitor_error", error=str(e), exc_info=True)
                await asyncio.sleep(interval)

    async def _shutdown(self) -> None:
        """Graceful shutdown: close all clients and DB."""
        log.info("shutting_down")
        self._running = False

        # Close WS clients
        await self.binance_ws.close()
        await self.polymarket_ws.close()
        if self.user_ws:
            await self.user_ws.close()
        await self.gamma_client.close()

        await close_db()
        log.info("shutdown_complete")
