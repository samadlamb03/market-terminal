# Strategy specifications (v0.1 hypotheses)

All numbers are starting hypotheses to test, not tuned values. All strategies are long-only, use completed bars only, and enter at the **next bar's open** after the signal.

## C. Swing momentum (daily) â€” built first

- **Rationale:** stocks that have outperformed tend to keep doing so for weeks to months (Jegadeesh & Titman 1993), possibly because investors under-react to news.
- **Data:** daily adjusted bars, universe filter, SPY, earnings dates from EDGAR 8-K filings.
- **Entry:** rank eligible stocks by 60-day return divided by 60-day volatility, skipping the latest 5 days (short-term reversal). Buy from the top 10% when price is above its 50-day average and SPY is above its 200-day average.
- **Exit:** close below the 20-day average, or a trailing stop 3 ATR below the highest close, or 20 trading days, whichever comes first.
- **Skip:** earnings announcement within the next 3 trading days.
- **Holding period:** 5-20 days.
- **Cost sensitivity:** low to moderate.
- **Where it fails:** sharp market rebounds after sell-offs (momentum crashes), choppy sideways markets.
- **Tests:** fixed-hold versus trend exit; 20-day versus 60-day lookback; with and without the regime filter.
- **Implementation:** `trading/strategies/swing_momentum.py`, run with `python scripts/signals.py --date YYYY-MM-DD`.
- **Rules added after the first run on real data (2024-06-28):**
  - *Minimum volatility 0.75% a day.* Treasury-bill funds (SGOV, BIL, SHV) rise almost every day with tiny moves, so return divided by volatility ranked them #1-15. They are not momentum trades.
  - *Leveraged and inverse funds excluded from the universe* (SOXL, NVDL, TQQQ...), since they are leverage.
  - The stop is 3 ATR below the close, so it varies widely: 2.5% to 36% on 2024-06-28 (median 7%). Position size must come from the stop distance (Phase 5), or volatile names would dominate risk.
- **Earnings skip applied (2026-12-17)** using SEC EDGAR (`trading/data/earnings.py`, see DATA_SOURCES.md). Upcoming dates are estimates, so any session within 5 sessions of the estimate counts as a possible earnings day. Funds and foreign companies have no 8-K earnings filings; their signals carry a warning saying the skip could not be applied to that stock.
- **First results (proposals only, nothing traded):**
  - 2026-12-08: no signals. SPY closed at $724.36 (matches Robinhood), below its 200-day average of $756.31, so the market filter blocks new buys.
  - 2024-06-28: 139 signals from 155 names in the top 10%. More signals than the 5-position limit is normal; the risk engine takes them in rank order.

## M. Monthly momentum v0.2 (daily data, monthly decisions)

- **Rationale:** the classic "12-1" momentum effect (Jegadeesh & Titman 1993).
- **Rules:** at each month-end close, rank eligible stocks with a positive return by their 12-month return skipping the latest month, and hold the top 5. A holding is sold at a review if it drops out of the top 10%. Between reviews the only exit is an emergency stop on a close 20% below the purchase price. Optional market filter: T-bills when SPY is below its 200-day average.
- **Implementation:** `trading/strategies/monthly_momentum.py`.
- **Result (2026-12-15): fails.** See `docs/results/free_strategy_comparison.md`.

## T. Index trend-following (daily data, monthly decisions)

- **Rationale:** time-series trend following on asset classes (Faber 2007; Moskowitz, Ooi & Pedersen 2012). The aim is to cut drawdowns, not to beat the market.
- **Rules:** equal weight across SPY, EFA, IEF, VNQ and DBC (or SPY alone). At each month-end, each fund is held only if it closed above its 200-day average; otherwise its slice goes to BIL (T-bills).
- **Implementation:** `trading/strategies/trend_following.py`.
- **Result (2026-12-15): lower return than SPY, much smaller drawdowns.** See `docs/results/free_strategy_comparison.md`.
- **Holdout 2024+ (run once): +7.1% a year, worst drop 9.0%** (SPY +16.8%, 18.8%). See `docs/results/trend_holdout.md`. GTAA5 is now paper-traded by the bot (docs/BOT.md).

## A. Momentum breakout (5-minute and 15-minute)

- **Rationale:** a break of a recent range on heavy volume may signal new information being priced in. Academic support for single stocks is thin.
- **Data:** intraday SIP bars for a liquid subset, sector ETF bars.
- **Entry:** close above the highest high of the prior 20 completed bars; price above session VWAP; relative volume above 1.5 (versus the same time of day over 20 sessions); stock outperforming its sector ETF today; regime not bearish. No entries in the first 15 minutes or after 15:00 ET.
- **Exit:** stop 1.5 ATR below entry; trailing stop once ahead by 1 ATR; flat by 15:55 ET.
- **Cost sensitivity:** high. Many small trades.
- **Where it fails:** range-bound days with false breakouts; wide spreads.
- **Tests:** 5 versus 15 minutes; stop multiples; time-of-day buckets.

## B. VWAP mean reversion (5-minute)

- **Rationale:** temporary selling pressure pushes price below fair value and liquidity providers are paid to absorb it (short-term reversal literature).
- **Entry:** price more than 2 standard deviations below VWAP (rolling z-score of the deviation), **then** a completed bar that closes above the previous bar's high (stabilisation). Skip when SPY is trending down below its own VWAP, and skip stocks with news-driven gaps over 5%.
- **Exit:** touch of VWAP; stop 1 ATR below the signal low; 12 bars maximum; flat by 15:55 ET.
- **Cost sensitivity:** very high. The target is small relative to the spread.
- **Where it fails:** trend days, bad-news days, where "oversold" keeps falling.
- **Tests:** z-score threshold; with and without the stabilisation rule.

## Shared signal format

Each signal records: symbol, strategy and version, timestamp, price, proposed entry, stop, exit rules, expected holding period, estimated cost, volatility, regime, liquidity, the feature values that triggered it, and a plain-English explanation built from those recorded values.

Expected return and probability fields stay **empty** until a strategy has enough out-of-sample trades to estimate them. No invented confidence scores.

## Later, research only

D (pairs), E (opening range), F (cross-sectional rebalancing) come after A-C are validated. D stays research-only: no short selling.
