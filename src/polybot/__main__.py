"""Entry point: python -m polybot."""

from __future__ import annotations

import argparse
import asyncio
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description="Polybot: 15-min crypto prediction market trader")
    parser.add_argument("--config", default="config/settings.yaml", help="Path to settings YAML")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    args = parser.parse_args()

    from polybot.utils.logging import setup_logging

    setup_logging(args.log_level)

    from polybot.config import load_settings
    from polybot.utils.logging import get_logger

    log = get_logger("main")
    settings = load_settings(args.config)

    log.info(
        "polybot_starting",
        mode=settings.mode,
        bankroll=settings.bankroll,
        strategies=list(settings.strategy.strategies_enabled),
    )

    from polybot.app import PolybotApp

    app = PolybotApp(settings)

    try:
        asyncio.run(app.start())
    except KeyboardInterrupt:
        log.info("keyboard_interrupt")
    finally:
        log.info("polybot_stopped")


if __name__ == "__main__":
    main()
