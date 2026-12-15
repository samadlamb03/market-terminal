# Strategy C v0.1 (swing momentum): backtest results

Run 2026-12-15 with `research/experiments/strategy_c_backtest.py`. Raw output: `storage/backtests/strategy_c/report.json`.

**Verdict: no edge. v0.1 fails in development and in validation, and is not taken forward to paper trading.** The holdout period (2024 onward) was not used, so it is still clean for a future version.

## Setup

- $10,000 simulated, daily decisions after the close, fills at the next open.
- Costs from real quotes: half the opening bid-ask spread by liquidity (3.4 to 19.3 bp per side), plus 1 bp slippage and the SEC fee on sells.
- Risk rules as specified: 0.25% planned risk per trade, max 10% per position, 5 positions, 1% of average volume, daily, weekly and drawdown stops.
- Universe rebuilt every day, delisted stocks included. A position in a stock that stops trading is sold at its last price.
- Engine check: told to buy and hold SPY, it returns 17.9% a year against SPY's 18.3% (the gap is the cash buffer and costs).

## Development period, 2017-2021

| Version | Yearly return | 90% range | Sharpe | Max drawdown | Trades | Win rate | Avg invested | Deflated Sharpe |
|---|---|---|---|---|---|---|---|---|
| v0.1 | -0.6% | -2.7% to +1.3% | -0.49 | -9.6% | 860 | 38% | 12% | 0.03 |
| Fixed 20-day hold | -0.1% | -2.0% to +1.7% | -0.35 | -5.2% | 290 | 47% | 11% | 0.06 |
| 20-day lookback | +0.5% | -1.4% to +2.3% | -0.14 | -5.1% | 436 | 39% | 13% | 0.14 |
| No market filter | -0.5% | -2.6% to +1.5% | -0.44 | -9.9% | 970 | 39% | 13% | 0.04 |
| v0.1 fully invested (research only) | +2.3% | -18% to +28% | 0.21 | -60% | 672 | 38% | 65% | 0.38 |
| **SPY buy and hold** | **+18.3%** | | **0.96** | -34% | | | 100% | |

Sharpe is measured against cash (BIL). The Deflated Sharpe is the probability that the true Sharpe is above zero after allowing for the 5 versions tried; 0.95 or more would be convincing.

## Why it fails

1. **The trend exit cuts winners short.** 732 of 860 trades (85%) were sold after about 5 days on a close below the 20-day average, losing 2.6% on average. The 96 trades that reached the 20-day limit averaged +23%. Momentum stocks are volatile and dip below a short average all the time.
2. **Costs were larger than the loss.** Before costs the strategy made about $290 in five years. Costs were $656. Opening spreads are wide, and 860 round trips add up.
3. **Even the edge before costs is tiny.** Fully invested, the signal returns 2.3% a year with a 60% drawdown, against 18.3% for SPY.
4. **The risk rules keep it mostly in cash.** 0.25% risk per trade with a ~8% stop gives positions of about 3%, so about 12% of the account is invested. That is the rules working as designed. It also means that even a good signal would grow slowly.

## Robustness checks

| Check | Yearly return | Sharpe |
|---|---|---|
| Costs x0 | +0.7% | -0.05 |
| Costs x1 | -0.6% | -0.49 |
| Costs x2 | -2.0% | -1.06 |
| Costs x3 | -3.4% | -1.64 |

- **Walk-forward:** choosing each year's version from the years before it picked "fixed hold" for 2019 (+0.7%) and 2020 (-0.5%), and "20-day lookback" for 2021 (+1.0%). Every result is near zero.
- **Drawdown shutdown as specified:** the 8% limit was hit on 2019-06-28, and trading stopped for good.
- **Year by year (v0.1):** 2017 -0.1%, 2018 -3.4%, 2019 -3.5%, 2020 +3.4%, 2021 +0.9%.

## Validation period, 2022-2023 (run once)

v0.1: -3.0% a year, Sharpe -3.1, max drawdown -6.7%, 271 trades, win rate 33%. SPY: +1.6% a year.

## Limitations

- No earnings-date skip (data not connected yet).
- No sector or correlation limits (Phase 5 risk engine).
- Free data starts in 2016, so 2017 is the first tradeable year; no 2008-style crisis is included.
- Delisted stocks are sold at their last traded price; the true outcome may be worse.
- The asset list (exchange, name) is today's, not point-in-time (see DATA_SOURCES.md).

## What this means

The strategy as specified does not work, and the variants tried do not rescue it. Any v0.2 has to be justified by the findings above, not tuned to them. For example, classic academic momentum ranks on 12-month returns and holds for a month, with no short trend exit. A new version would be tested on the development period, then validation, then the untouched holdout once.
