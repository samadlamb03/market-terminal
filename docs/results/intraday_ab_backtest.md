# Strategies A and B on 5-minute bars (2026-12-29)

**Verdict: both day-trading strategies lost money in every test.** That covers both universes, both periods and all three cost levels, including near-zero fund costs. Neither was profitable on most days, and in most tests few months were profitable. Neither is a candidate for paper alerts.

## Data

- 5-minute bars from Alpaca's free plan, using full-market (SIP) history, adjusted for splits and dividends, regular hours only. That is 127 symbols and 98 MB, stored in `storage/bars/5min/all/` by `scripts/download_5min.py`. The download used the paper keys for data only; no orders were placed.
- **Universes:**
  - The 4 index funds: SPY, QQQ, IWM and DIA.
  - Each day's 20 most-traded eligible stocks as of the previous day, with funds excluded and no hindsight. 123 different stocks appeared.
- **Periods**, fixed before the run: design 2017-2022, holdout 2023 to 2026-12-08.

## Rules (docs/STRATEGIES.md, code in trading/intraday/)

- **A, momentum breakout:**
  - **Entry:** a 5-minute close above the high of the prior 20 bars and above VWAP, with relative volume over 1.5. A stock must also be beating SPY since the open, and SPY must have closed above its 200-day average the day before. No entries before 9:45 or after 15:00.
  - **Exit:** a stop 1.5 ATR below entry, which trails 1.5 ATR below the high once the trade is 1 ATR ahead, and flat by 15:55.
- **B, VWAP reversion:**
  - **Entry:** price more than 2 standard deviations below VWAP, then a bar that closes above the previous bar's high. Skipped when SPY is below its own VWAP and falling, or after an opening gap over 5%.
  - **Exit:** a touch of VWAP, a stop 1 ATR below the low, 12 bars maximum, or flat by 15:55.
- **Fills and risk:**
  - Fills happen at the next bar's open. When a stop and a target both fall inside one bar, the stop is assumed first, and a gap through the stop fills at the bar's open.
  - The first signal of the day per symbol is taken.
  - Risk is 0.25% of equity per trade, at most 10% of equity per position, at most 5 positions open, no more than 100% invested, and a 1% daily loss stop.
- **Costs:**
  - The cost table (`configs/costs.yaml`) and 2x that.
  - For the 4 funds, an assumed **0.5 bp half-spread + 1 bp slippage**. This is about what SPY really costs, because the table overstates fund costs.

## Results ($10,000 start)

Net per trade is the average result after costs, in basis points (1 bp = 0.01%).

| Strategy | Universe | Costs | Period | Trades | Net per trade | Up days | Down days | Yearly | SPY yearly | Worst drop |
|---|---|---|---|---|---|---|---|---|---|---|
| A | funds | cost table | design | 2,186 | -10.7 bps | 11% | 49% | -3.4% | +11.2% | -18.6% |
| A | funds | cost table | holdout | 1,569 | -7.3 | 16% | 52% | -2.3% | +19.1% | -8.7% |
| A | funds | **fund-level** | design | 2,186 | **-2.2** | 20% | 40% | -0.7% | +11.2% | -4.8% |
| A | funds | **fund-level** | holdout | 1,569 | **-1.3** | 23% | 45% | -0.4% | +19.1% | -2.2% |
| A | stocks | cost table | design | 7,381 | -8.6 | 23% | 53% | -9.5% | +11.2% | -45.1% |
| A | stocks | cost table | holdout | 5,377 | -9.6 | 29% | 61% | -10.7% | +19.1% | -36.1% |
| B | funds | cost table | design | 3,088 | -13.1 | 17% | 63% | -5.6% | +11.2% | -29.4% |
| B | funds | cost table | holdout | 2,121 | -9.6 | 19% | 61% | -4.0% | +19.1% | -14.6% |
| B | funds | **fund-level** | design | 3,088 | **-5.4** | 32% | 47% | -2.4% | +11.2% | -13.8% |
| B | funds | **fund-level** | holdout | 2,121 | **-3.6** | 35% | 45% | -1.5% | +19.1% | -5.8% |
| B | stocks | cost table | design | 16,327 | -11.4 | 25% | 74% | -24.0% | +11.2% | -80.8% |
| B | stocks | cost table | holdout | 9,871 | -10.3 | 34% | 65% | -19.3% | +19.1% | -56.9% |

At 2x costs every row is worse: -5% to -33% a year. Every number, including the median day, the worst 5% of days, profitable months and the pattern-day-trader count, is in `intraday_ab_summary.csv`. Every trade at table costs is in `intraday_ab_trades.csv`.

## Why they lose

- **A: false breakouts.** About 94% of A trades exit at the stop, initial or trailing. The few that last until 15:55 make 34-98 bps, but there aren't nearly enough of them.
  - Win rate: 24-36%. A small win is about the same size as a small loss.
- **B: small wins, big losses.** About 55% of B exits touch VWAP, which nets only about -1 to +18 bps after costs. A stop costs 40-85 bps, and the 12-bar time exit costs 13-18 bps. That is the risk the spec already named: "oversold" stocks that keep falling.
- **Costs are about the same size as the edge.** Even at near-zero fund costs (about 3 bps a round trip), both still lose 1-5 bps a trade. So the rules themselves have no edge here; costs only add to the loss.

## About the daily-income goal

- **The best result for share of up days** is B on funds at fund-level costs: up on about 35% of days and down on about 45% (the rest had no trade). It still lost 1.5-2.4% a year.
- **Under these risk rules, daily swings are small:** a typical day was a few dollars on $10,000. Larger positions would make the same losses larger, not turn them into profits.
- **The day-trading rule:** every version breaks it on hundreds of days. Run with real money under $25,000, it would need a cash account (settled money only) or far fewer trades.

## Limits

- **Proxies for missing data:**
  - Stocks are compared with SPY instead of their sector fund, because there is no sector list on this PC.
  - The regime is SPY against its 200-day average.
- **Fills and costs:** fills are at 5-minute bar prices, and real fills can be worse. Stock costs come from the cost table, measured at 9:31, which may overstate midday costs a little. Even so, the fund test with near-zero costs still lost.
- **One version of each, untuned.** The spec's test grid was not run: 15-minute bars, other stop multiples, other z-score levels, and with or without the bounce-bar rule. Tuning on the design period could find a version that looks better there, and it would then have to pass the holdout once.
- **The holdout** (2023 onward) was used once here, as fixed in advance.

## Files

- Code: `trading/intraday/` (strategies, portfolio, scorecard, context, data). Tests: `tests/test_intraday.py`.
- Run: `python research/experiments/intraday_ab_backtest.py`.
