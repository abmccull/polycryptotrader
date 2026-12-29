"""Tests for Phase 2 components."""

import time

import pytest

from polybot.ingestion.price_buffer import PriceBuffer
from polybot.market_sync.index_parser import (
    parse_direction,
    parse_settlement_source,
    parse_strike,
    parse_symbol,
)
from polybot.market_sync.market_registry import ActiveMarket, MarketRegistry, MarketState
from polybot.market_sync.slug_generator import (
    current_slug,
    is_window_active,
    next_window_start,
    slug_from_window,
    time_to_expiry_s,
    window_start_for_time,
)


class TestPriceBuffer:
    """Test PriceBuffer functionality."""

    def test_push_and_get_last(self):
        buffer = PriceBuffer(maxlen=100)
        buffer.push(42000.0, 1234567890123)

        last = buffer.get_last()
        assert last == (42000.0, 1234567890123)

    def test_get_prices(self):
        buffer = PriceBuffer(maxlen=100)
        buffer.push(42000.0, 1000)
        buffer.push(42100.0, 2000)
        buffer.push(42200.0, 3000)

        prices = buffer.get_prices(3)
        assert prices == [42000.0, 42100.0, 42200.0]

        prices = buffer.get_prices(2)
        assert prices == [42100.0, 42200.0]

    def test_get_returns(self):
        buffer = PriceBuffer(maxlen=100)
        buffer.push(100.0, 1000)
        buffer.push(110.0, 2000)
        buffer.push(121.0, 3000)

        returns = buffer.get_returns(2)
        assert len(returns) == 2
        # log(110/100) ≈ 0.0953
        # log(121/110) ≈ 0.0953
        assert abs(returns[0] - 0.0953) < 0.001
        assert abs(returns[1] - 0.0953) < 0.001

    def test_len(self):
        buffer = PriceBuffer(maxlen=10)
        assert len(buffer) == 0

        buffer.push(42000.0, 1000)
        assert len(buffer) == 1

        for i in range(20):
            buffer.push(42000.0 + i, 1000 + i)

        # Should cap at maxlen
        assert len(buffer) == 10

    def test_thread_safety(self):
        import threading

        buffer = PriceBuffer(maxlen=1000)
        errors = []

        def pusher():
            try:
                for i in range(100):
                    buffer.push(42000.0 + i, 1000 + i)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=pusher) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0
        assert len(buffer) <= 1000


class TestSlugGenerator:
    """Test slug generation functions."""

    def test_window_start_for_time(self):
        # Test timestamp: 1739289600 = 2025-02-11 12:00:00
        # Should align to 15-minute boundary
        t = 1739289650.0  # 50 seconds after 12:00
        window = window_start_for_time(t)
        assert window == 1739289600  # Should round down to 12:00

        t = 1739290450.0  # 12:14:10
        window = window_start_for_time(t)
        assert window == 1739289600  # Should round down to 12:00

        t = 1739290500.0  # 12:15:00
        window = window_start_for_time(t)
        assert window == 1739290500  # Should be exact

    def test_current_slug(self):
        slug = current_slug("BTC")
        assert slug.startswith("btc-above-15m-")
        assert len(slug.split("-")) == 4

    def test_time_to_expiry_s(self):
        now = time.time()
        window = window_start_for_time(now)

        # Should be positive and <= 900
        expiry = time_to_expiry_s(window)
        assert 0 <= expiry <= 900

    def test_is_window_active(self):
        now = time.time()
        current_window = window_start_for_time(now)
        past_window = current_window - 1800
        future_window = current_window + 1800

        assert is_window_active(current_window)
        assert not is_window_active(past_window)
        assert not is_window_active(future_window)

    def test_next_window_start(self):
        now = time.time()
        current_window = window_start_for_time(now)
        next_window = next_window_start(now)

        assert next_window == current_window + 900

    def test_slug_from_window(self):
        window = 1739289600
        slug = slug_from_window("BTC", window, "above")
        assert slug == "btc-above-15m-1739289600"

        slug = slug_from_window("ETH", window, "below")
        assert slug == "eth-below-15m-1739289600"


class TestIndexParser:
    """Test index parser functions."""

    def test_parse_settlement_source(self):
        assert parse_settlement_source("kaiko:btcusd") == "kaiko"
        assert parse_settlement_source("binance:BTCUSDT") == "binance"
        assert parse_settlement_source("coinbase:BTC-USD") == "coinbase"
        assert parse_settlement_source("") == "binance"
        assert parse_settlement_source("unknown") == "binance"

    def test_parse_strike(self):
        assert parse_strike("Will BTC be above $42,000?") == 42000.0
        assert parse_strike("ETH below 3500.50") == 3500.50
        assert parse_strike("Will BTC close above $42000.00?") == 42000.0
        assert parse_strike("Random text") is None

    def test_parse_symbol(self):
        assert parse_symbol("Will BTC be above $42,000?") == "BTC"
        assert parse_symbol("ETH 15-minute market") == "ETH"
        assert parse_symbol("Bitcoin price above 40000") == "BTC"
        assert parse_symbol("Ethereum below 3000") == "ETH"
        assert parse_symbol("Random text") is None

    def test_parse_direction(self):
        assert parse_direction("Will BTC be above $42,000?") == "above"
        assert parse_direction("ETH below 3500") == "below"
        assert parse_direction("Greater than 40000") == "above"
        assert parse_direction("Less than 3000") == "below"
        assert parse_direction("Random text") is None


class TestMarketRegistry:
    """Test market registry."""

    def test_register_and_get(self):
        registry = MarketRegistry()

        market = ActiveMarket(
            symbol="BTC",
            strike=42000.0,
            window_start=1739289600,
            event_id="event1",
            condition_id="cond1",
            token_id_yes="token_yes_1",
            token_id_no="token_no_1",
        )

        registry.register(market)
        assert registry.count == 1

        retrieved = registry.get_by_event_id("event1")
        assert retrieved is not None
        assert retrieved.symbol == "BTC"

    def test_get_by_token(self):
        registry = MarketRegistry()

        market = ActiveMarket(
            symbol="BTC",
            strike=42000.0,
            window_start=1739289600,
            event_id="event1",
            condition_id="cond1",
            token_id_yes="token_yes_1",
            token_id_no="token_no_1",
        )

        registry.register(market)

        retrieved = registry.get_by_token("token_yes_1")
        assert retrieved is not None
        assert retrieved.event_id == "event1"

        retrieved = registry.get_by_token("token_no_1")
        assert retrieved is not None
        assert retrieved.event_id == "event1"

    def test_get_by_symbol(self):
        registry = MarketRegistry()

        market1 = ActiveMarket(
            symbol="BTC",
            strike=42000.0,
            window_start=1739289600,
            event_id="event1",
            condition_id="cond1",
            token_id_yes="token_yes_1",
            token_id_no="token_no_1",
        )

        market2 = ActiveMarket(
            symbol="BTC",
            strike=43000.0,
            window_start=1739290500,
            event_id="event2",
            condition_id="cond2",
            token_id_yes="token_yes_2",
            token_id_no="token_no_2",
        )

        registry.register(market1)
        registry.register(market2)

        btc_markets = registry.get_by_symbol("BTC")
        assert len(btc_markets) == 2

    def test_update_book(self):
        registry = MarketRegistry()

        market = ActiveMarket(
            symbol="BTC",
            strike=42000.0,
            window_start=1739289600,
            event_id="event1",
            condition_id="cond1",
            token_id_yes="token_yes_1",
            token_id_no="token_no_1",
        )

        registry.register(market)
        registry.update_book("token_yes_1", bid=0.52, ask=0.54)

        retrieved = registry.get_by_event_id("event1")
        assert retrieved is not None
        assert retrieved.best_bid_yes == 0.52
        assert retrieved.best_ask_yes == 0.54

    def test_retire(self):
        registry = MarketRegistry()

        market = ActiveMarket(
            symbol="BTC",
            strike=42000.0,
            window_start=1739289600,
            event_id="event1",
            condition_id="cond1",
            token_id_yes="token_yes_1",
            token_id_no="token_no_1",
        )

        registry.register(market)
        assert registry.count == 1

        retired = registry.retire("event1")
        assert retired is not None
        assert registry.count == 0

    def test_update_state(self):
        registry = MarketRegistry()

        market = ActiveMarket(
            symbol="BTC",
            strike=42000.0,
            window_start=1739289600,
            event_id="event1",
            condition_id="cond1",
            token_id_yes="token_yes_1",
            token_id_no="token_no_1",
            state=MarketState.ACTIVE,
        )

        registry.register(market)
        registry.update_state("event1", MarketState.SETTLING)

        retrieved = registry.get_by_event_id("event1")
        assert retrieved is not None
        assert retrieved.state == MarketState.SETTLING


class TestActiveMarket:
    """Test ActiveMarket class."""

    def test_update_book(self):
        market = ActiveMarket(
            symbol="BTC",
            strike=42000.0,
            window_start=1739289600,
            event_id="event1",
            condition_id="cond1",
            token_id_yes="token_yes_1",
            token_id_no="token_no_1",
        )

        market.update_book("token_yes_1", bid=0.52, ask=0.54)
        assert market.best_bid_yes == 0.52
        assert market.best_ask_yes == 0.54

        market.update_book("token_no_1", bid=0.46, ask=0.48)
        assert market.best_bid_no == 0.46
        assert market.best_ask_no == 0.48

    def test_get_mid_price(self):
        market = ActiveMarket(
            symbol="BTC",
            strike=42000.0,
            window_start=1739289600,
            event_id="event1",
            condition_id="cond1",
            token_id_yes="token_yes_1",
            token_id_no="token_no_1",
        )

        market.update_book("token_yes_1", bid=0.52, ask=0.54)
        assert market.get_mid_price_yes() == 0.53

        market.update_book("token_no_1", bid=0.46, ask=0.48)
        assert market.get_mid_price_no() == 0.47

    def test_get_spread(self):
        market = ActiveMarket(
            symbol="BTC",
            strike=42000.0,
            window_start=1739289600,
            event_id="event1",
            condition_id="cond1",
            token_id_yes="token_yes_1",
            token_id_no="token_no_1",
        )

        market.update_book("token_yes_1", bid=0.52, ask=0.54)
        spread_yes = market.get_spread_yes()
        assert spread_yes is not None
        assert abs(spread_yes - 0.02) < 0.0001

        market.update_book("token_no_1", bid=0.46, ask=0.48)
        spread_no = market.get_spread_no()
        assert spread_no is not None
        assert abs(spread_no - 0.02) < 0.0001


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
