# Architecture

One Python application (a "modular monolith"), run locally. No Docker, cloud or database server until something needs it.

## Flow

```
Alpaca / FRED / EDGAR
        │  ingest (backfill + daily update, validated)
        ▼
Parquet files  ──►  DuckDB queries
        │
        ▼
Universe (eligible symbols per date)
        │
        ▼
Features (indicators, computed only from past data)
        │
        ▼
Strategies  ──►  standard Signal objects (with explanation)
        │
        ▼
Ranking  ──►  Risk engine (can veto anything)  ──►  Orders
        │                                             │
        ▼                                             ▼
Backtester (simulated fills)              Alpaca PAPER broker
        │                                             │
        └──────────►  Journal + analytics  ◄──────────┘
                              │
                              ▼
                  FastAPI  ──►  Next.js dashboard (Phase 7)
```

The key design rule: **a strategy is one piece of code used by both the backtester and paper trading.** It receives data up to a timestamp and returns signals. Only the thing that fills the order differs.

## Layout

```
market-terminal/
  trading/
    data/          # provider clients, ingestion, validation, calendars
    universe/      # eligibility and liquidity filters per date
    features/      # indicator library
    strategies/    # one file per strategy + shared Signal type
    regime/        # market regime rules
    risk/          # position sizing, limits, kill switch
    portfolio/     # positions, cash, exposure
    backtesting/   # event-driven simulator, cost model, validation tools
    execution/     # broker interface, Alpaca paper adapter, reconciliation
    analytics/     # performance metrics, benchmarks
    journal/       # signal and trade log, explanations
    reporting/     # daily and weekly reports
  apps/
    api/           # FastAPI (Phase 7)
    dashboard/     # Next.js (Phase 7)
  research/        # notebooks and experiment records, never imported by trading/
  configs/         # YAML settings: universe, risk limits, strategy parameters
  storage/         # Parquet data, experiment results (gitignored)
  tests/
  scripts/         # command-line entry points
  docs/
```

## Choices and reasons

| Choice | Reason |
|---|---|
| Parquet + DuckDB | Fast columnar files, no server, reproducible snapshots. PostgreSQL only when live state needs it. |
| Polars for bulk data, pandas where libraries need it | Speed on hundreds of millions of 5-minute rows. |
| Own event-driven backtester, not VectorBT or Backtrader | As far as I know, open-source VectorBT is in maintenance mode (new work goes to the paid PRO version) and Backtrader is no longer actively maintained. A small engine we wrote is also one you can explain line by line. To be re-verified before Phase 4. |
| UTC storage, Eastern Time display | Per spec. Exchange calendar from `exchange_calendars`. |
| Paper-only guard | The broker adapter accepts only the paper endpoint URL and refuses to start otherwise. There is no live-trading code path. |
| Config in YAML, secrets in `.env` | Parameters are versioned in git; keys never are. |
| Every experiment saved | Config, git commit, data snapshot ID, seed, costs, results, and a running count of variants tried. |

## Data sets on disk

| Path | Contents | Used for |
|---|---|---|
| `storage/bars/daily/raw/` | Prices as traded (Alpaca SIP) | Universe filters, fills |
| `storage/bars/daily/adj/` | Our adjusted prices + `suspect` flag | Returns, indicators, signals |
| `storage/bars/daily/all/` | Alpaca's adjusted prices | Cross-check only |
| `storage/corporate_actions.parquet` | Splits, dividends, spin-offs | Building `adj` |
| `storage/adjustment_log.parquet` | Every event applied or skipped, with reason | Audit |
| `storage/assets.parquet` | Active and delisted assets, exchange, status | Universe |
| `storage/manifest.json` | Source, rows, dates, hash per file | Lineage, dataset version |

## Safety behaviour

If data is stale, the broker is unreachable, or positions cannot be reconciled with the broker, the system stops sending new orders and logs why. An order is recorded as filled only after the broker confirms it.
