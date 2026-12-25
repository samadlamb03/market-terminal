# Options bot backtest (2026-12-23)

**Verdict: the options bot loses money under every cost assumption tested, including in the holdout. It has not been switched on.**

## The rules tested

These are the rules from your request. Where you left something open, I filled it in; those choices are marked *(my choice)*.

- **Universe** *(my choice)*: 29 liquid names whose options are cheap enough for the risk rule.
  - Funds: XLF, EEM, FXI, EWZ, SLV, GDX, KRE, XLU, TLT, XLE, HYG.
  - Stocks: F, BAC, T, PFE, INTC, VZ, CSCO, WFC, C, KO, SOFI, AAL, CCL, KMI, SNAP, RIVN, MARA, PLTR.
- **Setup** *(my choice)*:
  - Calls: a new 20-day closing high while the close is above the 50-day average and the 50-day is above the 200-day.
  - Puts: the mirror image, a new 20-day low in a downtrend.
- **Contract**: calls or puts only, expiring 30-45 days out, strike nearest the stock price.
  - Liquid means at least 50 contracts traded on the signal day and trades on 3 of the last 5 days.
- **Size**: at most 1% of the slice ($100) lost if the -50% stop is hit. That means at most $200 of premium per trade, in whole contracts.
- **Limits**: at most 3 open positions, and one per stock.
- **Exits**: the option down 50%, up 50%, or at 21 days to expiry. Decisions are made after the close and filled the next day.
- **Earnings**: no new trade on a stock with earnings expected within 5 trading days, using SEC filings. Funds have no earnings.

## Costs

- Every buy pays half the bid/ask spread above the day's average traded price, and every sell receives half below it. Fees are $0.05 per contract each way.
- **Alpaca has no free history of option bid/ask quotes.** The only free quotes are today's.
  - Measured on Dec 22's closing quotes, the median half-spread was 7-19% of the price, depending on how cheap the option is (`configs/options_costs.yaml`).
  - Closing quotes are wider than mid-day ones, so I also tested fixed half-spreads of 2.5%, 5% and 10%. 2.5% is about the best a $1 option realistically gets.

## Results

Each run starts with $10,000. SPY means the same money in SPY over the same days, dividends included.

| Costs | Period | Trades | Win rate | Bot | SPY | Worst drop |
|---|---|---|---|---|---|---|
| Measured spreads | Design (Feb 2024 to Jun 2025) | 102 | 29% | **-24.5%** | +28.7% | -26.0% |
| Measured spreads | Holdout (Jul 2025 to Dec 2026) | 76 | 26% | **-33.3%** | +19.9% | -33.9% |
| Measured spreads | Full | 178 | 28% | **-49.6%** | +54.3% | -50.7% |
| 2.5% half-spread | Design | 108 | 44% | +8.3% | +28.7% | -11.2% |
| 2.5% half-spread | Holdout | 88 | 33% | **-26.5%** | +19.9% | -26.5% |
| 2.5% half-spread | Full | 196 | 39% | **-20.3%** | +54.3% | -33.8% |
| 5% half-spread | Full | 195 | 37% | **-29.9%** | +54.3% | -37.7% |
| 10% half-spread | Full | 189 | 34% | **-42.3%** | +54.3% | -43.7% |

With measured spreads:
- Half of all trades hit the -50% stop (99 of 178), 49 hit the +50% target, and 30 ran out of time.
- Calls lost $3,720 and puts lost $1,200.
- The worst single trade lost $137 (an overnight gap through the stop), more than the planned $100.

## Why it loses

- **Time decay and the spread work against every trade.** The stock has to move enough, soon enough, to beat both.
- **Breakouts in these names often reverse.** The 50% stop is hit about twice as often as the 50% target. A win rate near 30% can't pay for that.
- **The design period looked fine only with optimistic costs**, and the holdout lost under every cost level, so the design period's +8.3% was not a real edge.

## Limits of this test

- Daily bars only. The real fills and stop prices would differ.
- The test covers only about 3 years, because Alpaca's option history starts in February 2024.
- Spreads are assumed, not recorded history.
- Past earnings dates are known exactly. The live bot would have to estimate them, so it would skip earnings slightly less accurately.

None of these limits would turn a 20-50% loss into a profit.

## Files

- Rules: `trading/options/rules.py` (tests: `tests/test_options.py`).
- Backtest: `trading/options/backtest.py`. Free Alpaca data access: `trading/options/data.py`.
- Run with `python research/experiments/options_backtest.py`.
- Outputs: `options_backtest_summary.csv`, `options_trades.csv`, `options_equity.csv`.
