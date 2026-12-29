# Project status

Updated 2026-12-24. **Index trend bot running on Alpaca paper, with Telegram alerts.** Research phases 2-4 complete.

## Daily-income check (2026-12-26, local data only)

- **Tested:** buy-at-open, sell-at-close day trades on local daily bars, 2017-2026, with costs. Three rules (every day, gap down, gap up) on 4 index funds and on the day's 20 most-traded stocks.
- **Result:** no rule made money reliably. Before costs, the edges were -13 to +10 bps a trade, which is smaller than the costs. None was up on most days, and holding SPY beat all of them.
- Write-up: docs/results/daily_income_proxy.md.
- **Strategies A and B on 5-minute bars (2026-12-29):**
  - **Data:** 127 symbols, 2017-2026, free SIP history downloaded for data only.
  - **Result:** both lost money in every test, in both universes and both periods, at table costs, 2x costs and near-zero fund costs. Best case: A on funds at fund-level costs, -0.4% a year in the holdout. Neither is a paper-alerts candidate.
  - **Why:** A's breakouts mostly reverse to the stop. B's VWAP wins are smaller than its stop losses.
  - Write-up: docs/results/intraday_ab_backtest.md.

## Options bot: backtested and shelved (2026-12-24)

- A separate options bot was proposed. It would buy calls or puts 30-45 days out on 20-day breakouts, with 1% at risk per trade, at most 3 positions, and exits at -50%, +50% or 21 days to expiry. It was backtested first on Alpaca's free option bars, Feb 2024 to Dec 2026.
- **It lost money at every cost level tested:**
  - -50% with measured spreads.
  - -20% even with optimistic 2.5% half-spreads.
  - SPY gained 54% over the same period.
  - The holdout (Jul 2025 onward) lost 26-33% under every cost level.
- **Shelved:** the live bot, Telegram commands and dashboard tab were not built. The trend bot is unchanged.
- Write-up: docs/results/options_backtest.md. Code: trading/options/.

## Working now

- Alpaca **paper** account connected (read-only). Live URLs are refused.
- Daily bars since 2016 for 15,188 symbols, including 1,954 delisted.
- Our own adjusted prices, reconciled against Alpaca's (97% of tradeable symbols match to within one day over 11 years).
- Point-in-time universe with 8 rules: 2,406 eligible on 2026-12-08.
- Indicator library, tested for look-ahead.
- Strategy C (swing momentum) produces ranked buy proposals with stops, exit rules and plain-English reasons. **Nothing is traded.**
- 50 unit tests passing.

## Latest signals

- 2026-12-08: none. SPY is below its 200-day average, so the market filter blocks new buys.
- 2024-06-28 (an uptrend, as a check): 139 proposals, led by CORZ, AMSC, EAT, BOOT, VITL.

## Open items

1. ~~Earnings dates~~ **Done 2026-12-17.**
   - Signals now skip stocks with earnings expected within 3 trading days, using SEC EDGAR 8-K Item 2.02 filings.
   - Upcoming dates are estimates: the median error is 1 session, and 95% are within 5.
   - Funds and foreign companies can't be checked, and their signals say so.
   - On 2024-06-28, 1 of 139 proposals was skipped, and 30 had no SEC earnings data.
   - Details are in DATA_SOURCES.md.
2. **Where the bot runs** (checked 2026-12-17, docs/RUNNING_OPTIONS.md).
   - It runs on time when the PC is on and signed in, and should wake the PC from sleep.
   - It does not run while the PC is off or signed out. It catches up when the PC is next on, as on Dec 15 after an unexpected shutdown.
   - Options: keep the PC ($0), GitHub Actions ($0), a cloud server (about $4-6/month) or PythonAnywhere (about $10/month).
   - **Chosen: GitHub Actions. Running in the cloud since 2026-12-17.**
     - Weekday runs after the close, plus a backup run. Keys are in encrypted GitHub Secrets.
     - After each run the bot commits its paper record to `paper_trading/`, a public track record.
     - Test run #2 sent the phone message and committed the record. The Windows task is disabled.
3. **Dashboard, first slice: done 2026-12-17** (`dashboard/`, guide in docs/DASHBOARD.md).
   - A password-protected Streamlit page. It shows positions, recent trades, P&L vs the same money in SPY, and today's signal for each fund with a plain-English reason.
   - It also charts the final-exam backtest against SPY.
   - It only reads data; it never places orders. The password lives in `.streamlit/secrets.toml`, which is gitignored.
   - Live online (free, Streamlit Community Cloud): https://market-terminal-trend-bot.streamlit.app. Keys and password are in Streamlit's encrypted secrets.
4. **README "For recruiters" section: done 2026-12-17.** It covers what the project does, the key results (no strategy beat SPY; the trend bot halved the worst drop), the skills it shows and a dashboard screenshot (`docs/images/dashboard.jpg`).
5. Strategies A and B need 5-minute data and the $99/month real-time data decision.

## Bot replay, 2017-2026 (2026-12-18)

- The live bot's own code was replayed through ten years with costs. It matches the research engine to within 0.9%.
- Bot: +5.3% a year, worst drop 9.8%. SPY: +14.2% a year, worst drop 33.8%.
- In the 2020 crash the bot fell 5.3% vs SPY's 33.8%; in the 2022 bear market, 4.0% vs 24.5%.
- The 12% pause never triggered. Details: docs/results/bot_replay.md.

## Phase 4 (backtesting): engine done, Strategy C v0.1 failed

- The backtest engine reproduces SPY buy-and-hold (17.9% vs 18.3% a year), and 58 tests pass.
- Strategy C v0.1: -0.6% a year in 2017-2021 against SPY's +18.3%, and -3.0% a year in 2022-2023. No version tried has an edge. Full write-up: docs/results/strategy_c_v0.1.md.
- The 2024-onward holdout is untouched, kept for a future version.

## Free-data strategies compared (2026-12-15)

Momentum v0.2 and index trend-following were also tested (docs/results/free_strategy_comparison.md). **Nothing beats buying and holding SPY.** Trend-following on 5 index funds cut the worst drop from 34% to 8% but returned 6.9% a year against 18.3%. 11 versions have been tried in total; the 2024+ holdout is still untouched.

## Paper bot running (2026-12-15)

The user chose the low-drawdown trend portfolio and approved the rule exceptions. The holdout was used once for it: +7.1% a year, worst drop 9.0% (SPY: +16.8%, 18.8%). The bot runs on Alpaca paper as a weekday scheduled task; its first monthly review is after the close on 2026-12-31. See docs/BOT.md.

**Telegram alerts working (confirmed 2026-12-17).** Phone messages go to the user's private Telegram bot. The evening updates for Dec 15 and Dec 16 were delivered by the scheduled task, and a test alert sent on Dec 17 was accepted by Telegram. The Dec 15 run happened at 1:16 am instead of 5:30 pm, probably because the PC was asleep; see the open item on keeping the bot running.

**Next:** paper-trade for 3-6 months against SPY. The first monthly review is after the close on 2026-12-31.

## Weekly experiment (2026-12-15)

The user asked for a weekly bot. Four weekly/rotation versions were tested on 2017-2023 (docs/results/weekly_experiment.md). None beat the monthly bot once risk is counted, and none beat SPY; 15 versions have been tried in total. The bot stays monthly and now sends an evening update each trading day.
