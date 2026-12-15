# market-terminal

A personal quantitative research lab and **paper-only** trading platform for US stocks and ETFs.
It scans a dynamic universe, tests rules-based strategies without look-ahead bias, sizes trades through an
independent risk engine, and (later) paper trades on Alpaca. There is no live-trading code path: the app
refuses to start with any broker address other than Alpaca's paper endpoint.

No strategy in this repository has been shown to be profitable. Results, including failures, are written up in `docs/`.

## Status

| Phase | Status |
|---|---|
| 1. Research and architecture | Done |
| 2. Market data | Done: 15,188 symbols since 2016 incl. delisted; own adjusted prices reconciled against Alpaca |
| 3. Strategies | Strategy C (swing momentum) signals working; A and B later |
| 4. Backtesting | Engine built and checked against SPY. Strategy C v0.1: **no edge** ([results](docs/results/strategy_c_v0.1.md)). Momentum v0.2 and index trend-following: neither beats SPY ([comparison](docs/results/free_strategy_comparison.md)) |
| Paper bot | Index trend bot running on Alpaca paper, monthly, with phone alerts ([guide](docs/BOT.md), [final exam](docs/results/trend_holdout.md)) |
| 5-9 | Not started |

Details: [docs/ROADMAP.md](docs/ROADMAP.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Setup (Windows PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .
Copy-Item .env.example .env      # then open .env and paste your Alpaca PAPER keys
```

## Commands

| Command | What it does |
|---|---|
| `pytest` | Runs the test suite (no keys or internet needed) |
| `python scripts/check_connection.py` | Confirms the paper keys work; read-only |
| `python scripts/backfill.py --symbols SPY QQQ AAPL` | Downloads daily history for a few symbols (quick test) |
| `python scripts/backfill.py` | Downloads/updates daily history for every active asset on a major exchange |
| `python scripts/backfill.py --include-inactive --only-inactive` | Downloads delisted stocks (reduces survivorship bias) |
| `python scripts/build_adjusted.py` | Builds our own split/dividend/spin-off adjusted prices and compares them with Alpaca's |
| `python scripts/universe.py --date 2024-03-15` | Shows which securities were eligible that day and why others weren't |
| `python scripts/survivorship_check.py` | Measures how many delisted stocks the free data covers |
| `python research/experiments/spread_estimator_check.py` | Reproduces the spread-estimator experiment |

## Layout

```
trading/      platform code (data, universe, features, strategies; risk and backtesting to come)
scripts/      command-line entry points
configs/      research parameters (YAML)
research/     experiments, never imported by trading/
docs/         specifications, data sources, research notes, roadmap
tests/        pytest suite
storage/      downloaded data (not committed)
```

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Data sources](docs/DATA_SOURCES.md) · [Research](docs/RESEARCH.md) ·
[Strategies](docs/STRATEGIES.md) · [Backtesting](docs/BACKTESTING.md) · [Risk management](docs/RISK_MANAGEMENT.md) ·
[Roadmap](docs/ROADMAP.md) · [Changelog](CHANGELOG.md)
