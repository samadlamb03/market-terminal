# Daily-income check: same-day trades on local daily bars (2026-12-26)

**Verdict: none of the 6 simple day-trading rules made money reliably after costs.** Most lost money in both periods. None was up on more than half of its trading days. The one result near zero (fund gap-down buys in the holdout, +0.1% a year) is too small and inconsistent to count as an edge.

## What was tested, and why this way

- **Limits of this test:** no internet downloads and no credentials, so it uses only the daily bars already in `storage/`. These include each day's open and close, so a trade that **buys at the 9:30 open and sells at the 4:00 close** (one day trade, nothing held overnight) can be tested honestly.
- **Rules**, fixed before any result was seen (`trading/intraday/daily_proxy.py`):
  - **Every day:** buy at the open and sell at the close, every day. This is the baseline.
  - **Gap down** (the idea behind Strategy B, a reversal): buy when the open is at least half a typical daily move below yesterday's close.
  - **Gap up** (the idea behind Strategy A, momentum): buy when the open is at least half a typical move above yesterday's close.
  - A typical move is the standard deviation of the previous 20 daily returns.
- **Universes:**
  - The 4 big index funds: SPY, QQQ, IWM and DIA, at 25% of equity each.
  - The 20 most-traded eligible stocks as of the previous day, at 10% each with at most 10 a day. Funds are excluded. The list is rebuilt daily from `storage/panel/universe.parquet`, so there is no hindsight; 123 different stocks appeared.
- **Costs:**
  - Half the bid/ask spread plus slippage on each side, from `configs/costs.yaml`. These were measured on real 9:31 quotes, which suits an opening fill. The SEC fee applies on sells.
  - A 2x cost test was also run.
- **Periods:** design 2017-2022, holdout 2023 to 2026-12-08 (the last local bar). $10,000 start, compounding.

## Results (1x costs)

"Edge" is the average same-day return per trade, before and after costs, in basis points (1 bp = 0.01%). "Up days" is the share of all trading days with a profit.

| Universe | Rule | Period | Trades | Edge before costs | Edge after costs | Up days | Yearly return | SPY yearly | Worst drop |
|---|---|---|---|---|---|---|---|---|---|
| Funds | every day | design | 6,040 | +0.1 | -10.9 | 45% | -24.9% | +11.2% | -82% |
| Funds | every day | holdout | 3,948 | +1.9 | -7.3 | 47% | -17.6% | +19.1% | -58% |
| Funds | gap down | design | 917 | +4.1 | -6.8 | 11% | -2.8% | +11.2% | -22% |
| Funds | gap down | holdout | 622 | +9.8 | +0.7 | 12% | +0.1% | +19.1% | -10% |
| Funds | gap up | design | 1,287 | +7.2 | -4.3 | 15% | -2.4% | +11.2% | -18% |
| Funds | gap up | holdout | 838 | -5.8 | -14.9 | 16% | -7.8% | +19.1% | -28% |
| Stocks | every day | design | 15,090 | -0.4 | -9.9 | 49% | -24.3% | +11.2% | -82% |
| Stocks | every day | holdout | 9,870 | -1.8 | -10.8 | 49% | -27.4% | +19.1% | -80% |
| Stocks | gap down | design | 3,309 | +6.3 | -3.3 | 28% | -2.5% | +11.2% | -28% |
| Stocks | gap down | holdout | 2,421 | -0.7 | -9.7 | 34% | -7.0% | +19.1% | -36% |
| Stocks | gap up | design | 4,243 | +5.4 | -4.1 | 36% | -3.4% | +11.2% | -23% |
| Stocks | gap up | holdout | 3,057 | -12.6 | -21.6 | 36% | -16.3% | +19.1% | -53% |

At 2x costs, every row loses money. All the numbers, including the median day, the worst 5% of days, profitable months and the pattern-day-trader count, are in `daily_income_proxy_summary.csv`.

## What this says about the daily-income goal

- **Before costs, the edges are tiny:** -13 to +10 bps a trade, and they flip sign between periods. Costs are about 9 bps a round trip, which is larger than every edge found.
- **Even the best rule doesn't pay most days.** Fund gap-down buys traded on a quarter of days, and only half of those days were profitable. The other days earn nothing. A day trader also needs good days large enough to cover the bad ones. Here the worst 5% of traded days lost $105-$240 on $10,000.
- **The day-trading rule would block these as specified.** With under $25,000 in a margin account, more than 3 day trades in 5 trading days is not allowed. Every rule here goes over that on hundreds of days, so with real money under $25,000 it would need a cash account, which can only trade with settled money, or far fewer trades.
- **Holding SPY made +11% a year in the design period and +19% in the holdout,** with none of these trades.

## Limits

- **Open-to-close is not true intraday trading.** It cannot use stops, VWAP or breakouts during the day. Those are what strategies A and B need, and they need minute data, which isn't on this PC.
- **Costs for SPY, QQQ, IWM and DIA are probably overstated.** The cost table puts all names trading over $1 billion a day in one group at 3.35 bps a side, while SPY's real spread is nearer 0.2 bps. With fund-level costs, fund gap-down buys might keep a few bps a trade. That is the only lead worth checking on minute data, and it is not a proven edge.
- **Fills are at the official open and close prices.** Real opening and closing fills can be worse, especially for stocks.
- **Stock list:** funds are recognised by name ("ETF", "iShares", "SPDR" and so on), so a few may slip through. Both share classes of Alphabet (GOOG and GOOGL) can appear together.
- **These rules were tried once, with no tuning.** Trying many variants on the same data would make chance results look real.

## Built for the next step (tested, not yet run on real data)

- `trading/intraday/strategies.py`: Strategies A (momentum breakout) and B (VWAP reversion) on 5-minute bars, as written in docs/STRATEGIES.md.
  - Fills happen at the next bar's open.
  - When a stop and a target both fall inside one bar, the stop is assumed first. A stop that gaps fills at the bar's open.
  - Positions are flat by 15:55.
  - The filters that need other data (relative volume, sector strength, market regime) are optional inputs.
- `trading/intraday/portfolio.py`: the spec's risk rules.
  - 0.25% risk per trade and 10% per position.
  - At most 5 positions open and no more than 100% invested.
  - A daily loss stop at 1%.
- `trading/intraday/scorecard.py`: the day-by-day scorecard used above, including the pattern-day-trader count.
- Tests: `tests/test_intraday.py`, 12 tests on synthetic bars.

## Next steps (each needs your OK)

1. **Get 5-minute history:** Alpaca's free plan includes historical 5-minute bars. Downloading them needs your OK to use the paper keys for data only. With that data, run A and B through the code above.
2. **Cheaper costs for the 4 funds:** measure real SPY/QQQ/IWM/DIA spreads to test the one lead fairly.
3. **Only a strategy that passes both periods after costs** would get a paper-alerts trial, separate from the trend bot. No live trading.
