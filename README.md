# Polybot

Polybot is a Python 3.12 research and paper-trading toolkit for Polymarket 15-minute crypto binary markets. The default configuration watches BTC and ETH, estimates a short-horizon probability that spot finishes above a strike, and records simulated fills in SQLite.

This repository is for offline tests, local research, and paper-mode experiments. Live order placement stays disabled unless an operator sets both `POLYBOT_MODE=live` and `POLYBOT_ALLOW_LIVE=true`. Do not enable live mode as part of ordinary development.

There is no web UI. You interact with the project through the CLI, YAML config, environment variables, and JSON logs.

## What you can do here

- Run the unit test suite without network access.
- Typecheck and lint the package.
- Replay stored ticks through the offline backtest runner.
- Inspect strategy, fee, sizing, and risk modules.
- Optionally run paper mode later, which reads public market data and simulates fills.

Paper mode still opens public websockets if you start the bot. The commands in the quick start below stay offline.

## Requirements

- Python 3.12
- [uv](https://docs.astral.sh/uv/) 0.14.0 or compatible
- Git

The lockfile is `uv.lock`. CI installs with `uv sync --frozen`.

## Quick start

```bash
git clone https://github.com/abmccull/polycryptotrader.git
cd polycryptotrader
uv sync --extra dev --group dev
uv run ruff check src tests scripts
uv run mypy src tests scripts
uv run pytest tests -q
uv build
```

`pytest` skips tests marked `integration` by default. Those tests can construct the live CLOB client and are not part of the normal research loop.

## Repository layout

```
src/polybot/           Application package
  app.py               Async orchestrator
  config.py            YAML + environment settings
  ingestion/           Binance, Gamma, and Polymarket market-data clients
  market_sync/         15-minute window discovery and registry
  models/              Probability, GARCH, fees, microstructure
  strategy/            Signal generation and Kelly sizing
  risk/                Kill switch, portfolio limits, settlement buffer
  execution/           Paper executor; live executor exists but is gated
  storage/             SQLite models, tick store, trade logger
config/                Non-secret settings and fee schedule
scripts/               Market listing, tick collection, backtest CLI
tests/                 Unit tests and offline backtest helpers
docs/AUDIT-2026-12.md  December 2026 health audit
```

## Configuration

Non-secret parameters live in `config/settings.yaml`. Copy `.env.example` to `.env` only if you need local overrides. Leave credential fields empty for research.

| Variable | Default | Meaning |
| --- | --- | --- |
| `POLYBOT_MODE` | `paper` | `paper` simulates fills. `live` is refused unless the allow flag is set. |
| `POLYBOT_ALLOW_LIVE` | `false` | Second gate for the existing live executor. Keep this false. |
| `POLYBOT_BANKROLL` | `100.0` | Paper bankroll in USDC accounting units. |

Fee math uses the schedule in `config/fee_schedule.yaml`:

```text
taker_fee(p) = p * (1 - p) * fee_rate
```

With the checked-in `fee_rate` of `0.0625`, the taker fee peaks at `0.015625` when `p = 0.50`.

`config/settings.yaml` lists four strategy names. The running app currently wires the threshold strategy only. Treat the other strategy modules as research code until a separate change wires them.

## Tests

```bash
uv run pytest tests -q
uv run pytest tests/unit/test_decision_engine.py -q
```

Useful coverage areas:

- Probability, fees, GARCH, microstructure, calibration
- Threshold and the other strategy modules on synthetic books
- Decision engine ranking and dedupe
- Kelly sizing and visible-depth caps
- Portfolio limits, kill switch, settlement buffer
- Paper executor accounting
- Offline backtest runner on synthetic ticks

Do not run `pytest -m integration` unless you intend to exercise live-client code. This README does not ask you to do that.

## Offline backtest

The backtest runner reads a SQLite tick database. It does not place orders.

```bash
uv run python scripts/backtest_run.py \
  --data path/to/ticks.db \
  --start 2026-01-01 \
  --end 2026-01-02
```

If you do not already have a tick database, stay with the unit tests. Collecting ticks requires a network connection to public market data and is outside the default research loop.

## Optional paper runtime

Paper mode is the supported runtime if you later choose to watch public feeds. It still needs network access. It does not need wallet keys.

```bash
cp .env.example .env
# keep POLYBOT_MODE=paper and POLYBOT_ALLOW_LIVE=false
uv run python -m polybot --config config/settings.yaml --log-level INFO
```

Stop with Ctrl+C. Logs are JSON on stderr.

Do not start this process as part of CI, and do not point it at a funded wallet.

## Docker

The image defaults to paper mode and installs from the lockfile.

```bash
docker build -t polybot:local .
```

`docker-compose.yml` and `deploy/` exist for a later operator review. Do not push images or deploy from a documentation or health-pass change.

## Development commands

| Task | Command |
| --- | --- |
| Install | `uv sync --extra dev --group dev` |
| Lint | `uv run ruff check src tests scripts` |
| Typecheck | `uv run mypy src tests scripts` |
| Test | `uv run pytest tests -q` |
| Build | `uv build` |

GitHub Actions runs the same install, lint, typecheck, test, and build steps on pushes to `main` and on pull requests.

## Safety rules for contributors

- Keep `POLYBOT_MODE=paper` and `POLYBOT_ALLOW_LIVE=false`.
- Do not add order types, wallet flows, or new live execution paths in a research change.
- Do not commit `.env`, private keys, API secrets, or local `*.db` files.
- Do not invent backtest returns, win rates, or fill statistics. If a number is unknown, mark it as a placeholder.
- Prefer unit tests with synthetic books and ticks.

## Known limitations

- Paper fills assume an immediate fill at the requested price.
- GARCH annualization currently uses a 252-session factor. Crypto trades every day; changing that constant is a research decision.
- Only the threshold strategy is attached to the live app loop.
- The live executor remains in the tree behind the allow flag. Leave it unused.

See `docs/AUDIT-2026-12.md` for the December 2026 health findings, ranked by impact.

## License

No license file is checked in. Ask the repository owner before redistributing the code.
