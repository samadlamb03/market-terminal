# Free-data strategies compared: momentum v0.2 and index trend-following

Run 2026-12-15 with `research/experiments/compare_strategies.py`. Raw output is in `storage/backtests/compare/`. The setup matches `strategy_c_v0.1.md`: $10,000 simulated, next-open fills, opening-spread costs from real quotes, and delisted stocks included. Sharpe is measured against T-bills (BIL). The Deflated Sharpe counts all **11** versions tried so far, including the 5 Strategy C versions.

**Verdict: none of these beats simply holding SPY.** Index trend-following is the only one that did what it set out to do: it had much smaller losses than SPY, at the cost of much lower returns. Momentum v0.2 is close to a coin flip with huge swings. The holdout (2024 onward) is still untouched.

## Development, 2017-2021

| Version | Yearly return | 90% range | Sharpe | Worst drop | Trades/yr | Avg invested | Return at 2x costs | Deflated Sharpe |
|---|---|---|---|---|---|---|---|---|
| **SPY buy and hold** | **+18.3%** | | **0.96** | **-34%** | | 100% | | |
| T: SPY above its 200-day average, else T-bills | +11.1% | +1% to +21% | 0.82 | -23% | 2 | 96% | +10.9% | 0.54 |
| T: 5 index funds (GTAA5) | +6.9% | +2% to +11% | 0.87 | **-8%** | 9 | 97% | +6.0% | 0.58 |
| M v0.2, 5 x 20% | +6.3% | -30% to +62% | 0.36 | -56% | 14 | 92% | +5.7% | 0.18 |
| M v0.2 + market filter, 5 x 20% | -17.0% | -42% to +16% | -0.18 | -71% | 18 | 90% | -18.1% | 0.02 |
| M v0.2, spec risk rules | +0.7% | -3% to +4% | -0.04 | -7% | 13 | 7% | +0.8% | 0.03 |
| M v0.2 + filter, spec risk rules | -0.1% | -2% to +2% | -0.30 | -5% | 16 | 17% | -0.3% | 0.01 |
| C v0.1 (for reference) | -0.6% | -3% to +1% | -0.49 | -10% | 172 | 12% | -2.0% | 0.00 |

A Deflated Sharpe of 0.95 or more would be convincing evidence of skill. The best here is 0.58.

## Validation, 2022-2023 (each run once)

| Version | Yearly return | Sharpe | Worst drop |
|---|---|---|---|
| **SPY buy and hold** | **+1.6%** | 0.02 | **-25%** |
| T: SPY only | -4.5% | -0.66 | -22% |
| T: GTAA5 | -0.5% | -0.55 | **-9%** |
| M v0.2, 5 x 20% | -16.1% | -0.39 | -61% |
| M v0.2 + filter, 5 x 20% | -9.1% | -0.33 | -41% |
| M v0.2, spec risk rules | +0.2% | -1.31 | -3% |
| M v0.2 + filter, spec risk rules | +0.9% | -1.59 | -1% |
| C v0.1 | -3.0% | -3.12 | -7% |

## What we learned

1. **Index trend-following does what it claims.** Through the 2022 bear market GTAA5 fell at most 9%, while SPY fell 25%. The price is giving up most of the gains in strong years: 6.9% a year against 18.3%. It's a way to sleep at night, not a way to beat the market.
2. **Monthly momentum in 5 stocks is a lottery.** The 12-month top ranks are dominated by the most volatile stocks: crypto miners, meme stocks and biotech. 39-50 emergency stops lost more than all the winners made. Adding the market filter made it worse in 2017-2021, because it changed which wild stocks were bought and when.
3. **The spec's risk rules make any stock strategy almost cash.** At 0.25% risk to a 20% stop, momentum invests about 7% of the account. The results are near zero whatever the signal does.
4. **The 8% drawdown shutdown would stop every strategy with real stock exposure.** SPY-only trend-following hits it in February 2018. GTAA5 avoided it in development but hit it in March 2023.
5. **Costs matter less for monthly strategies.** Returns barely move at 2x costs, unlike v0.1.

## Limitations

- Seven years of history, and two of them (validation) have now been seen by every version.
- Asset lists and fund names are today's (see DATA_SOURCES.md).
- Cash in the account earns nothing; T-bill slices earn the BIL return.
- The index-fund strategies need an exception to the 10% single-position limit (configured as `position_limit_exempt`). That must be approved before any paper trading.
