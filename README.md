# market-terminal

## For recruiters

**What it is:** a research lab for testing trading ideas honestly, and a small bot that runs the one idea that held up. The bot trades **paper money only** on Alpaca. It holds five index funds (US stocks, international stocks, Treasuries, real estate, commodities) while each is above its 200-day average, and moves that slice to T-bills when it isn't. It runs itself in the cloud every weekday, texts me a plain-English update, and publishes its record in [`paper_trading/`](paper_trading/).

**Key results (honest version):**
- **No strategy beat simply holding SPY.** I tested 15 versions across momentum, swing-trading and trend-following. Each was judged on data it never saw during design, and the scores were adjusted for the number of tries.
- **The trend bot cut the worst drop roughly in half.** On a 2024–2026 holdout, run once and never re-tuned:

  | | Trend bot | SPY buy and hold |
  |---|---|---|
  | Yearly return | +7.1% | +16.8% |
  | Worst drop | **−9.0%** | −18.8% |
  | Volatility | 7.6% | 16.1% |

- **The live bot's code was replayed through ten years** (2017–2026), with costs and no rule changes. It fell 5.3% in the 2020 crash vs SPY's 33.8%, and earned +5.3% a year vs SPY's +14.2% ([replay](docs/results/bot_replay.md)).

  It trades return for stability. That is a "lose less" result, not market-beating skill ([write-up](docs/results/trend_holdout.md)).

- **I tested an options bot and chose not to launch it.** Buying calls and puts on 20-day breakouts lost 49.6% with measured bid/ask spreads (Feb 2024 to Dec 2026) while SPY gained 54.3%. It lost 20.3% even with optimistic costs. Spreads and time decay outweighed the signal ([write-up](docs/results/options_backtest.md)).

- **Day trading didn't pay either.** On ten years of 5-minute bars (2017–2026), a momentum-breakout strategy and a VWAP-reversion strategy both lost money in every test: index funds and the most-traded stocks, design and holdout periods, and every cost level, including near-zero fund costs. False breakouts and "oversold" stocks that kept falling outweighed the wins ([write-up](docs/results/intraday_ab_backtest.md)).

**Skills it shows:**
- **Financial data engineering:** 11 years of daily prices for 15,000+ US securities, including 1,954 delisted ones to avoid survivorship bias. I computed my own split- and dividend-adjusted prices and reconciled them against the vendor's.
- **Backtesting without fooling myself:**
  - No look-ahead, with real trading costs.
  - Separate development, validation and holdout periods.
  - The Deflated Sharpe ratio to account for many tries.
  - Failures written up as carefully as successes ([Strategy C](docs/results/strategy_c_v0.1.md), [comparison](docs/results/free_strategy_comparison.md)).
- **Risk management:** position limits, an 8% drawdown alert and an automatic pause at 12%.
- **Automation and APIs:** Python, Alpaca's brokerage API, SEC EDGAR filings (earnings dates), GitHub Actions scheduling and Telegram alerts.
- **Software quality:** 122 automated tests, keys kept out of the code, and no live-trading path.
- **Communication:** every signal comes with a plain-English reason, and the dashboard is built for non-programmers.

**Dashboard:** live at **[market-terminal-trend-bot.streamlit.app](https://market-terminal-trend-bot.streamlit.app)** (password-protected, read-only; password on request; [guide](docs/DASHBOARD.md)):

![Trend bot dashboard: value vs SPY, positions, the 2024–2026 backtest chart and today's signals](docs/images/dashboard.jpg)

---

## About the project

A personal quantitative research lab and **paper-only** trading platform for US stocks and ETFs.
It scans a dynamic universe, tests rules-based strategies without look-ahead bias, and paper trades on
Alpaca through a bot with its own position and drawdown limits. There is no live-trading code path: the app
refuses to start with any broker address other than Alpaca's paper endpoint.

No strategy in this repository has been shown to be profitable. Results, including failures, are written up in `docs/`.

## Status

| Phase | Status |
|---|---|
| 1. Research and architecture | Done |
| 2. Market data | Done: 15,188 symbols since 2016 incl. delisted; own adjusted prices reconciled against Alpaca |
| 3. Strategies | Strategy C (swing momentum) signals working; A and B later |
| 4. Backtesting | Engine built and checked against SPY. Strategy C v0.1: **no edge** ([results](docs/results/strategy_c_v0.1.md)). Momentum v0.2 and index trend-following: neither beats SPY ([comparison](docs/results/free_strategy_comparison.md)) |
| Paper bot | Index trend bot running on Alpaca paper, monthly, in the cloud (GitHub Actions), with phone alerts ([guide](docs/BOT.md), [final exam](docs/results/trend_holdout.md)) |
| Dashboard | First slice done: password-protected Streamlit page ([guide](docs/DASHBOARD.md)) |
| 5. Risk | Bot-level limits done; general risk engine not started |
| 8. Forward test | Started: first trades Jan 2027, results vs SPY after 3-6 months |
| 9. Advanced research | Not started |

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
trading/      platform code (data, universe, features, strategies, backtesting, the paper bot)
dashboard/    the Streamlit dashboard
paper_trading/ the bot's public paper record, committed after each cloud run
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
