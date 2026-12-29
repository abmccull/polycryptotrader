"""YAML + .env config loader -> frozen dataclasses."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, TypeVar

import yaml
from dotenv import load_dotenv

T = TypeVar("T")

_LIVE_TRUE = {"1", "true", "yes"}


def live_orders_allowed() -> bool:
    """Return True only when an operator explicitly opts into live orders."""
    return os.getenv("POLYBOT_ALLOW_LIVE", "").strip().lower() in _LIVE_TRUE


@dataclass(frozen=True)
class TimingConfig:
    main_loop_ms: int = 100
    market_scan_s: int = 60
    garch_refit_s: int = 300
    heartbeat_s: int = 30
    redemption_s: int = 60
    tick_persist_s: int = 10


@dataclass(frozen=True)
class SizingConfig:
    kelly_fraction: float = 0.25
    min_bet: float = 5.0
    max_bet: float = 200.0
    liquidity_cap: float = 0.60


@dataclass(frozen=True)
class RiskConfig:
    max_drawdown_pct: float = 0.25
    max_single_market_pct: float = 0.15
    max_total_deployed_pct: float = 0.50
    consecutive_loss_limit: int = 5
    circuit_breaker_minutes: int = 30
    data_latency_max_ms: int = 500
    settlement_buffer_s: int = 15


@dataclass(frozen=True)
class StrategyConfig:
    min_ev: float = 0.02
    strategies_enabled: tuple[str, ...] = ("threshold",)


@dataclass(frozen=True)
class VolatilityConfig:
    garch_window: int = 500
    vol_floor: float = 0.005
    vol_regime_multiplier: float = 1.5


@dataclass(frozen=True)
class ExitConfig:
    enabled: bool = True
    house_money_threshold: float = 2.0
    take_profit_threshold: float = 1.5
    take_profit_pct: float = 0.50
    breakeven_arm_threshold: float = 1.25
    trailing_stop_pct: float = 0.15
    trailing_stop_late_pct: float = 0.08
    late_regime_seconds: int = 300
    urgency_exit_seconds: int = 120
    urgency_zone_low: float = 0.30
    urgency_zone_high: float = 0.70
    deep_itm_threshold: float = 0.85
    exit_retry_wait_s: int = 5


@dataclass(frozen=True)
class PolymarketConfig:
    clob_host: str = "https://clob.polymarket.com"
    gamma_host: str = "https://gamma-api.polymarket.com"
    ws_market: str = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
    ws_user: str = "wss://ws-subscriptions-clob.polymarket.com/ws/user"
    chain_id: int = 137


@dataclass(frozen=True)
class BinanceConfig:
    ws_url: str = "wss://stream.binance.com:9443/ws"
    symbols: tuple[str, ...] = ("btcusdt", "ethusdt")


@dataclass(frozen=True)
class DatabaseConfig:
    path: str = "polybot.db"

    @property
    def url(self) -> str:
        return f"sqlite+aiosqlite:///{Path(self.path).resolve()}"

    @property
    def sync_url(self) -> str:
        return f"sqlite:///{Path(self.path).resolve()}"


@dataclass(frozen=True)
class FeeSchedule:
    fee_rate: float = 0.0625
    maker_rebate_rate: float = 0.001


@dataclass(frozen=True)
class Settings:
    mode: str = "paper"
    timing: TimingConfig = field(default_factory=TimingConfig)
    sizing: SizingConfig = field(default_factory=SizingConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    strategy: StrategyConfig = field(default_factory=StrategyConfig)
    volatility: VolatilityConfig = field(default_factory=VolatilityConfig)
    exits: ExitConfig = field(default_factory=ExitConfig)
    polymarket: PolymarketConfig = field(default_factory=PolymarketConfig)
    binance: BinanceConfig = field(default_factory=BinanceConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    fees: FeeSchedule = field(default_factory=FeeSchedule)

    # Secrets loaded from .env
    poly_private_key: str = ""
    poly_funder_address: str = ""
    poly_api_key: str = ""
    poly_api_secret: str = ""
    poly_api_passphrase: str = ""
    bankroll: float = 100.0

    @property
    def is_paper(self) -> bool:
        return self.mode == "paper"


def _build_sub(cls: type[T], data: dict[str, Any] | None) -> T:
    """Build a frozen dataclass from a dict, ignoring unknown keys."""
    if data is None:
        return cls()
    valid = {f.name for f in fields(cls)}  # type: ignore[arg-type]
    filtered: dict[str, Any] = {k: v for k, v in data.items() if k in valid}
    # Convert lists to tuples for frozen dataclass
    for k, v in list(filtered.items()):
        if isinstance(v, list):
            filtered[k] = tuple(v)
    return cls(**filtered)


def load_settings(config_path: str = "config/settings.yaml") -> Settings:
    """Load settings from YAML + .env overlay."""
    load_dotenv()

    # Load YAML
    cfg_file = Path(config_path)
    if cfg_file.exists():
        with open(cfg_file) as f:
            raw = yaml.safe_load(f) or {}
    else:
        raw = {}

    # Load fee schedule
    fee_file = Path(config_path).parent / "fee_schedule.yaml"
    if fee_file.exists():
        with open(fee_file) as f:
            fee_raw = yaml.safe_load(f) or {}
    else:
        fee_raw = {}

    return Settings(
        mode=os.getenv("POLYBOT_MODE", raw.get("mode", "paper")),
        timing=_build_sub(TimingConfig, raw.get("timing")),
        sizing=_build_sub(SizingConfig, raw.get("sizing")),
        risk=_build_sub(RiskConfig, raw.get("risk")),
        strategy=_build_sub(StrategyConfig, raw.get("strategy")),
        volatility=_build_sub(VolatilityConfig, raw.get("volatility")),
        exits=_build_sub(ExitConfig, raw.get("exits")),
        polymarket=_build_sub(PolymarketConfig, raw.get("polymarket")),
        binance=_build_sub(BinanceConfig, raw.get("binance")),
        database=_build_sub(DatabaseConfig, raw.get("database")),
        fees=_build_sub(FeeSchedule, fee_raw),
        poly_private_key=os.getenv("POLY_PRIVATE_KEY", ""),
        poly_funder_address=os.getenv("POLY_FUNDER_ADDRESS", ""),
        poly_api_key=os.getenv("POLY_API_KEY", ""),
        poly_api_secret=os.getenv("POLY_API_SECRET", ""),
        poly_api_passphrase=os.getenv("POLY_API_PASSPHRASE", ""),
        bankroll=float(os.getenv("POLYBOT_BANKROLL", "100.0")),
    )
