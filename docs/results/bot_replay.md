# Bot replay: the live bot's own code, 2017–2026

Run 2026-12-18 with `research/experiments/bot_replay.py`. Daily values are in `bot_replay_equity.csv`.

## Why

The earlier tests ran the strategy through the research backtest engine. The live bot is a separate, simpler program (`trading/bot/core.py`). This replay feeds ten years of history through **the bot's actual functions**, the same ones that run every evening on GitHub Actions. It answers two questions:

1. Does the bot do what was tested?
2. What would ten years of it have looked like, including the 2020 crash and the 2022 bear market?

**No rule was changed or tuned.** This checks the code; it is not a new test of the idea. The 2024+ final exam was already used once ([trend_holdout.md](trend_holdout.md)). This replay passes through that period again, but nothing was adjusted afterwards.

## How it trades (as the bot does)

- **Decides** after the close on the last trading day of each month, using dividend-adjusted closes.
- **Fills** at the next morning's open, paying the measured spread and slippage (`configs/costs.yaml`).
- **Whole shares** only. If the price gaps up overnight and cash runs short, the buy is cut to what the cash allows. This happened 3 times, each time by a single share of BIL.
- **Dividends** are included through adjusted prices. On Alpaca they arrive as cash.
- **Drawdown rules** apply as live: an alert at 8% below the peak and a pause at 12%.

## Result: $10,000 from January 2017 to December 2026

| Period | Bot: yearly return | Bot: worst drop | SPY: yearly return | SPY: worst drop |
|---|---|---|---|---|
| Development 2017–2021 | +7.0% | −8.0% | +18.1% | −33.8% |
| Validation 2022–2023 | −1.4% | −9.8% | +1.3% | −24.5% |
| Final exam 2024–2026 | +7.0% | −9.0% | +17.0% | −18.8% |
| **Whole period** | **+5.3%** | **−9.8%** | **+14.2%** | **−33.8%** |

- **Ending value:** the bot turns $10,000 into $16,616; SPY turns it into $37,286.
- **Smoothness:** the bot's volatility is 7.3% a year vs SPY's 17.9%. Its Sharpe ratio (vs T-bills) is 0.42 vs SPY's 0.70.
- **2020 crash** (Feb 19 to Mar 23): the bot fell 5.3%, SPY 33.8%.
- **2022 bear market** (Jan 3 to Oct 12): the bot fell 4.0%, SPY 24.5%.
- **Trading:** 207 trades in ten years, about 21 a year. Over half (105) are T-bill (BIL) adjustments.
- **Alerts and pauses:** the 8% alert would have fired 3 times (Dec 2022, Apr 2025, Nov 2026). The 12% pause never triggered.

## Does the bot match the research engine?

**Yes.** Over ten years, the bot's value and the research engine's never differ by more than **0.9%**, and they end 0.75% apart. The small gap comes from rounding to whole shares and the 1% cash buffer the bot keeps for overnight price gaps. Each period's figures match the engine's to within 0.1 point.

The validation figures here (−1.4% a year) differ from [free_strategy_comparison.md](free_strategy_comparison.md) (−0.5%). That's because this replay enters 2022 already holding positions from 2021; the earlier test started 2022 fresh in cash.

## Verdict

The live bot faithfully implements the strategy that was tested. The ten-year picture matches the earlier findings: **it does not beat SPY.** It earned about a third of SPY's yearly return, but its worst drop was under a third of SPY's. It is a "lose less" strategy, not a "make more" strategy.
