"""Unit tests for settings loading."""

from __future__ import annotations

from pathlib import Path

from polybot.config import Settings, live_orders_allowed, load_settings


class TestLoadSettings:
    def test_defaults_when_file_missing(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.delenv("POLYBOT_MODE", raising=False)
        monkeypatch.delenv("POLYBOT_BANKROLL", raising=False)
        settings = load_settings(str(tmp_path / "missing.yaml"))
        assert settings.mode == "paper"
        assert settings.is_paper
        assert settings.bankroll == 100.0
        assert settings.strategy.min_ev == 0.02

    def test_yaml_and_env_overlay(self, tmp_path: Path, monkeypatch) -> None:
        config_dir = tmp_path
        (config_dir / "settings.yaml").write_text(
            "mode: paper\n"
            "strategy:\n"
            "  min_ev: 0.05\n"
            "  strategies_enabled:\n"
            "    - threshold\n"
            "sizing:\n"
            "  kelly_fraction: 0.10\n",
            encoding="utf-8",
        )
        (config_dir / "fee_schedule.yaml").write_text(
            "fee_rate: 0.05\nmaker_rebate_rate: 0.002\n",
            encoding="utf-8",
        )
        monkeypatch.setenv("POLYBOT_MODE", "paper")
        monkeypatch.setenv("POLYBOT_BANKROLL", "250.5")
        settings = load_settings(str(config_dir / "settings.yaml"))
        assert settings.strategy.min_ev == 0.05
        assert settings.strategy.strategies_enabled == ("threshold",)
        assert settings.sizing.kelly_fraction == 0.10
        assert settings.fees.fee_rate == 0.05
        assert settings.bankroll == 250.5

    def test_settings_are_frozen(self) -> None:
        settings = Settings()
        try:
            settings.mode = "live"  # type: ignore[misc]
            raised = False
        except Exception:
            raised = True
        assert raised


class TestLiveOrdersAllowed:
    def test_defaults_to_false(self, monkeypatch) -> None:
        monkeypatch.delenv("POLYBOT_ALLOW_LIVE", raising=False)
        assert live_orders_allowed() is False

    def test_false_values_stay_closed(self, monkeypatch) -> None:
        monkeypatch.setenv("POLYBOT_ALLOW_LIVE", "false")
        assert live_orders_allowed() is False

    def test_explicit_true_opens_the_gate(self, monkeypatch) -> None:
        monkeypatch.setenv("POLYBOT_ALLOW_LIVE", "true")
        assert live_orders_allowed() is True
