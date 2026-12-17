# Roadmap and status

Updated 2026-12-17.

| Phase | Scope | Done when | Status |
|---|---|---|---|
| 1. Research and architecture | Provider comparison, research plan, architecture, strategy, backtest and risk specs | Docs in `docs/` reviewed and approved | **Done** (approved 2026-12-08) |
| 2. Market data | Alpaca client, daily backfill since 2016, validation, Parquet storage, dynamic universe, data health report | Universe rebuilds for any past date; validation tests pass; survivorship gap measured | **Done** 2026-12-14. 15,188 symbols incl. delisted; own adjusted prices reconciled with Alpaca (see DATA_SOURCES.md). 5-minute data comes later with strategies A/B. |
| 3. Strategies | Feature library; strategy C, then A and B; look-ahead tests | Each strategy emits standard signals and passes the truncation test | **Strategy C done** 2026-12-15 (feature library, signals with explanations, truncation tests). Earnings skip applied from SEC EDGAR (2026-12-17). A and B need 5-minute data. |
| 4. Backtesting | Event-driven simulator, cost model, walk-forward, benchmarks | C, A, B each have a written result, pass or fail | **Engine done** 2026-12-15 (event-driven, real-quote costs, risk rules, 58 tests). **C v0.1: fail**, see docs/results/strategy_c_v0.1.md. Momentum v0.2 fails; index trend-following trails SPY but has much smaller drawdowns (docs/results/free_strategy_comparison.md). Holdout used once for GTAA5 (docs/results/trend_holdout.md); its paper bot runs from 2026-12 (docs/BOT.md). |
| 5. Risk | Sizing, limits, kill switch, failure simulations | Risk tests pass, including rejected trades | **Partly done.** The trend bot has its own limits: 20% per fund, an 8% drawdown alert, an automatic pause at 12%, and pause/resume by phone. A general risk engine for several strategies is not built yet. |
| 6. Paper trading | Alpaca paper adapter, order management, reconciliation | A full day runs unattended and reconciles | **Done for the trend bot** 2026-12-17. It runs unattended on GitHub Actions every weekday, reconciles fills with Alpaca paper, uses unique order ids, and catches up missed days. Its record is committed to paper_trading/ (docs/BOT.md). An adapter for intraday strategies comes with A and B. |
| 7. Dashboard | FastAPI + Next.js, in slices: Overview, Scanner, Terminal first | Pages show real recorded data | **First slice done** 2026-12-17, in Streamlit instead of FastAPI + Next.js to keep it small. It shows positions, trades, P&L vs SPY and signals with reasons, behind a password, live at market-terminal-trend-bot.streamlit.app (docs/DASHBOARD.md). Scanner and Terminal pages are not built. |
| 8. Forward test | Daily and weekly reports, 3-6 months of paper results | Evaluation criteria in the spec, section 26 | **Started** 2026-12-15 for the trend bot. The first trades are at the Dec 31 review, filling Jan 4. Evening updates go to the phone daily. Results vs SPY are due after 3-6 months, around April-July 2027. |
| 9. Advanced research | Machine learning, pairs, regime models | Only with measured justification | Not started |

## Changes from the spec, with reasons

1. **Strategy C first, then A and B.** C needs only daily data, has the best evidence, and can be paper traded honestly on the free plan.
2. **Intraday strategies are paper traded live only after a data decision.** Free real-time data is IEX only and will not match the backtest data.
3. **Own backtester** instead of VectorBT or Backtrader.
4. **Docker and CI deferred** until there is something to deploy.
5. **Dashboard built in slices.** Thirteen pages at once would stall everything else.
6. **No historical spread filter.** Tested daily-bar spread estimators and found them unable to resolve 0.15%; spread checked on real quotes live, cost model calibrated on sampled real quotes.

## Credentials needed

| What | Where | Cost | Needed for |
|---|---|---|---|
| Alpaca **paper** API key and secret | alpaca.markets, sign up, switch to Paper, "Generate API keys" | $0 | Phase 2 onward |
| FRED API key | fred.stlouisfed.org, My Account, API Keys | $0 | Regimes (Phase 3) |
| Contact email for SEC EDGAR | Your choice (set 2026-12-17) | $0 | Earnings dates (Phase 3) |

Keys go in `.env` (copy `.env.example`). Never paste them into chat or commit them.
