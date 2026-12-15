# Final exam: index trend-following (GTAA5) on untouched 2024+ data

Run once, on 2026-12-15, with `research/experiments/trend_holdout.py`. The script refuses to run again. The strategy was chosen and frozen beforehand (see `free_strategy_comparison.md`). Nothing has been changed since to improve this result.

Rules tested were the paper bot's: 5 funds (SPY, EFA, IEF, VNQ, DBC), each a 20% slice held only while above its 200-day average, otherwise in BIL (T-bills); monthly decisions; next-open fills with measured costs; $10,000 simulated.

## Result, 2024-01-02 to 2026-12-08

| | Trend bot | SPY buy and hold |
|---|---|---|
| Total return | +22.3% | +57.4% |
| Yearly return | **+7.1%** (90% range +0.6% to +14.2%) | +16.8% |
| Worst drop | **-9.0%** | -18.8% |
| Sharpe (vs T-bills) | 0.38 | 0.78 |
| Volatility | 7.6% | 16.1% |
| Yearly return at 2x costs | +6.6% | |
| Trades | 28 in ~3 years | |

- Year-end value of the $10,000: 2024 $10,611, 2025 $11,427, 2026 (to Dec 8) $12,235.
- The 8% alert would have fired once, on 2025-04-07 (the April 2025 sell-off). The 12% pause never triggered.

## Verdict

The result is consistent with development and validation. The strategy roughly halves the worst drop, and it earns well under half of SPY's return in a rising market. It passed as a "lose less" strategy. It did not show an ability to beat the market, and it was never expected to.
