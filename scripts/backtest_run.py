"""CLI backtest entry point."""

from __future__ import annotations

import argparse
import asyncio

from polybot.utils.logging import setup_logging, get_logger

log = get_logger("backtest")


async def main(args: argparse.Namespace) -> None:
    setup_logging("INFO")

    from polybot.tests.backtest.runner import BacktestRunner
    from polybot.tests.backtest.data_loader import load_tick_data
    from polybot.tests.backtest.report import generate_report
    from polybot.config import load_settings

    settings = load_settings(args.config)
    log.info("backtest_starting", data=args.data, start=args.start, end=args.end)

    ticks = await load_tick_data(args.data, args.start, args.end)
    log.info("data_loaded", tick_count=len(ticks))

    runner = BacktestRunner(settings)
    results = await runner.run(ticks)

    report = generate_report(results)
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Polybot Backtester")
    parser.add_argument("--data", required=True, help="Path to tick database")
    parser.add_argument("--start", required=True, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", required=True, help="End date (YYYY-MM-DD)")
    parser.add_argument("--config", default="config/settings.yaml")
    asyncio.run(main(parser.parse_args()))
