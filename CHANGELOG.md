# Changelog

## 0.12.0 — 2026-12-18 — Ten-year replay of the bot's own code

### Added
- `research/experiments/bot_replay.py` runs the live bot's functions (`trading/bot/core.py`) day by day from 2017 to 2026, with trading costs and no rule changes.
  - The bot matches the research engine to within 0.9%.
  - Results: +5.3% a year with a 9.8% worst drop, vs SPY's +14.2% and 33.8%.
  - Write-up: `docs/results/bot_replay.md`.
- The dashboard has a third chart tab: "10 years (bot's own code)".

## 0.11.1 — 2026-12-17 — README for recruiters

### Added
- A "For recruiters" section at the top of the README covering:
  - what the project does;
  - the key results, including that no strategy beat SPY and that the trend bot reduced the drawdown;
  - the skills it shows;
  - a dashboard screenshot.

## 0.11.0 — 2026-12-17 — Dashboard, first slice

### Added
- A password-protected Streamlit dashboard (`dashboard/app.py`, read-only) showing:
  - positions and recent trades;
  - P&L vs the same money in SPY;
  - the final-exam backtest chart;
  - today's signals with plain-English reasons.
- `dashboard/data.py` with 8 tests. Total: 98 tests.
- `docs/results/trend_holdout_equity.csv`: the holdout equity curve vs SPY, so the chart works without local data.
- `docs/DASHBOARD.md`. The password lives in `.streamlit/secrets.toml` (gitignored); the repo has only a template.

## 0.10.0 — 2026-12-17 — Bot runs in the cloud

### Added
- GitHub Actions workflow (`.github/workflows/trend-bot.yml`), paper only:
  - Runs on weekdays after the close, with a backup run.
  - Takes keys from encrypted GitHub Secrets.
  - Has a manual "Run workflow" button, with an optional phone test message.
- The bot's records live in `paper_trading/` (setting `BOT_DIR`) and are committed after each run: a public paper track record.
- `docs/RUNNING_OPTIONS.md`: what happens when the PC is asleep or off, and the hosting options with costs.

### Changed
- The Windows scheduled task is disabled. The bot runs in one place only.

### Fixed (found in the first cloud runs)
- Python on GitHub couldn't find the project's own code (`PYTHONPATH`).
- Two back-to-back runs clashed when saving. Each run now starts from the latest record.

## 0.9.0 — 2026-12-17 — Earnings dates from SEC EDGAR

### Added
- `trading/data/earnings.py`:
  - Reads earnings release days from 8-K Item 2.02 filings. A filing after the close counts for the next session.
  - Estimates upcoming dates from the same quarter a year earlier. Measured accuracy: median error 1 session, 95% within 5.
  - Requests are point in time, cached and rate-limited.
- Strategy C signals apply the 3-day earnings skip. The blanket "skip NOT applied" warning is replaced by:
  - a per-stock line, e.g. "next expected around Jan 27";
  - a per-stock warning for funds and foreign companies.
- 8 tests (90 total).

### Fixed
- `calendar.add_sessions` now counts backwards for negative numbers.

## 0.8.0 — 2026-12-15 — Weekly experiment; evening updates

### Added
- The bot now sends an evening update every trading day: slice value, today's change and the change since the start.
- The trend strategy now takes weekly and rotation options. `research/experiments/compare_weekly.py` tests them; results are in `docs/results/weekly_experiment.md`.
- 2 tests (82 total).

### Result
- Weekly checking did not help. GTAA5 weekly made 4.8% a year against 6.9% monthly, with a deeper drop. The faster versions only made more by taking bigger drops, and they lost more in 2022–23. The bot stays monthly.

## 0.7.0 — 2026-12-15 — Index trend bot on Alpaca paper

### Added
- Paper trading bot for Strategy T (`trading/bot/`, `scripts/bot.py`, guide in `docs/BOT.md`).
  - Runs as a weekday 5:30 pm Windows scheduled task and trades at month-end.
  - Sends Telegram messages and obeys pause/resume/status.
  - Alerts at an 8% drop and pauses at 12%.
  - Uses unique order ids, so a re-run cannot double-trade.
  - Catches up a missed month-end and refuses stale prices.
- Risk-rule exceptions for the bot, approved by the user (docs/RISK_MANAGEMENT.md).
- One-time holdout result (`docs/results/trend_holdout.md`): +7.1% a year with a worst drop of 9.0%, against SPY's +16.8% and 18.8%.
- 14 bot tests (80 total).

## 0.6.0 — 2026-12-15 — Momentum v0.2 and index trend-following tested

### Added
- Strategy interface (`trading/strategies/base.py`): the engine now runs any strategy, with risk-based or weight-based sizing and `position_limit_exempt` for index funds.
- Strategy M v0.2 (monthly 12-1 momentum) and Strategy T (index trend-following, GTAA5 and SPY-only).
- Indicator `ret_12m_skip1m`; index funds EFA, IEF, VNQ and DBC in the backtest history.
- `research/experiments/compare_strategies.py`; results in `docs/results/free_strategy_comparison.md`.
- 8 tests (66 total).

### Result
- Nothing beats buying and holding SPY. Trend-following cut the worst drop from 34% to 8% (GTAA5) but returned 6.9% a year against 18.3%. Momentum v0.2 is high-variance with no reliable edge. The holdout is untouched.

## 0.5.0 — 2026-12-15 — Backtesting engine; Strategy C v0.1 fails

### Added
- Daily universe and indicator history for backtests (`trading/backtest/panel.py`, `scripts/build_panel.py`), self-checked against the scanner.
- Event-driven backtest engine with next-open fills, the risk rules, loss stops, the drawdown shutdown and delisting handling.
- Cost model calibrated on real Alpaca quotes (`configs/costs.yaml`).
- Metrics: bootstrap ranges, Deflated Sharpe, SPY/QQQ/cash benchmarks.
- Strategy C study: 5 versions, cost stress, walk-forward, validation. Written up in `docs/results/strategy_c_v0.1.md`.
- Strategy variant switches in `Params`; shared `candidates()` ranking used by both signals and backtest.
- 8 engine tests (58 total).

### Result
- Strategy C v0.1 has no edge: -0.6% a year in 2017-2021 (SPY +18.3%), -3.0% a year in 2022-2023. The holdout is untouched.

## 0.4.0 — 2026-12-15 — Strategy C signals

### Added
- Feature library (`trading/features/indicators.py`): returns, moving averages, volatility, ATR, RSI, relative volume, highest close. Every value is checked to be unchanged when later bars are deleted.
- Standard `Signal` record and Strategy C, swing momentum (`trading/strategies/`), with plain-English explanations built from the recorded values, and exit rules.
- `scripts/signals.py --date`; calendar `next_session` / `add_sessions`.
- Universe rules 7 (one ticker per company) and 8 (no leveraged or inverse funds).
- 28 tests (50 total).

### Found on real data
- Treasury-bill funds topped the momentum ranking: added a 0.75% minimum daily volatility.
- Leveraged ETFs (NVDL, AAPU) were eligible: excluded.
- PRMW and PRMB counted twice in 2024: deduplicated.

## 0.3.0 — 2026-12-14 — Phase 2 complete

### Added
- Delisted symbols downloaded (1,954).
- Ticker-rename history (`fetch_renames`, `symbol_segments`, `events_for`) and per-symbol choice between rename and merger interpretations.
- Universe rule 6: symbols whose adjusted prices fail reconciliation are excluded (`exclude_disputed_adjustments`).
- 2 tests (22 total).

### Fixed
- **Corporate actions silently truncated at 1,000 rows** by the library default; now unlimited, with a warning on round counts.
- Unit splits (SPAC units) no longer treated as price splits.
- Adjustment build saves lineage in batches instead of rewriting a 7 MB file per symbol (about 10x faster).

## 0.2.0 — 2026-12-09

### Added
- Full daily backfill since 2016 (13,234 active symbols) and delisted-symbol download (`--include-inactive`).
- Corporate actions download and our own adjusted price series (`trading/data/adjust.py`, `scripts/build_adjusted.py`) with an event log and `suspect` flags.
- Research scripts: `adjustment_audit.py`; findings on close accuracy and delisted coverage in DATA_SOURCES.md.
- 6 adjustment tests (18 total).

### Fixed
- Paper URL check accepts Alpaca's `/v2` form of the paper endpoint (live still refused).
- Downloads no longer retry requests that can never succeed (e.g. invalid symbol).
- Survivorship check skips CUSIP-style IDs and non-major exchanges.
- **Crash safety:** an interrupted download left 8 half-written data files and a damaged manifest. Saves are now atomic (temporary file, then rename); unreadable files are quarantined as `.corrupt` and re-downloaded; a damaged manifest is rebuilt from the data files. 2 tests added (20 total).

## 0.1.0 — 2026-12-08

### Added
- Phase 1 documents: architecture, data-source comparison, research plan, strategy, backtesting and risk specifications, roadmap.
- Phase 2 data layer: settings with paper-only guard, NYSE calendar, daily-bar validation, Parquet storage with lineage, Alpaca daily-bar client (SIP history), incremental ingestion with restatement detection, point-in-time universe filter.
- Scripts: `check_connection`, `backfill`, `universe`, `survivorship_check`.
- Experiment: daily spread estimators versus known simulated spreads.
- 11 unit tests.

### Changed
- Replaced the original five-ticker research-terminal brief with the master platform specification.
- Dropped the historical 0.15% spread filter after the estimator experiment; spread is checked on live quotes instead.
