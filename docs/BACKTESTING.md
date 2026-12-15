# Backtesting methodology

## Rules that prevent fooling ourselves

| Risk | Control |
|---|---|
| Look-ahead bias | Strategies only see bars completed before the decision time. Orders fill at the next bar's open, never the signal bar's close. A test feeds each strategy truncated data and checks the signals do not change. |
| Survivorship bias | Universe rebuilt for each date from data available then. Missing delisted names on free data is measured and stated in every report. |
| Data leakage | Any scaling or ranking uses only past data. For machine learning later: purged, embargoed cross-validation, never random splits. |
| Overfitting | Three fixed periods (below). Every variant tried is counted. Sharpe ratios are reported with the Deflated Sharpe adjustment (Bailey & López de Prado 2014). Prefer flat, stable parameter regions over a single peak. |
| Unrealistic fills | Cost model below. If a stop and target are both hit in one bar, assume the stop came first. Gaps through a stop fill at the open, not the stop price. Order size capped at 1% of the bar's volume. |

## Data periods

| Period | Dates | Use |
|---|---|---|
| Development | 2016 – 2021 | Build and tune, using walk-forward windows inside it |
| Validation | 2022 – 2023 | Check chosen settings; limited re-use |
| Holdout | 2024 – today | Run **once** per strategy version, result recorded whatever it is |

History starts in 2016 because that is where the free data starts. It includes the 2018 correction, 2020 crash and 2022 bear market, but no 2008-style crisis. That is a stated limitation.

## Cost model (default, per side)

- Commission: $0 (Alpaca), plus regulatory fees on sells.
- Half the bid-ask spread, from a table by dollar-volume bucket calibrated on a sample of real Alpaca historical quotes (floor of 1 basis point). Daily high/low spread estimators were tested and rejected as too noisy.
- Slippage: 2 basis points for intraday market orders, 1 for daily opens.
- Every result is also shown at 2x and 3x these costs. A strategy that dies at 2x is not robust.

## Stress tests

Walk-forward results, parameter sensitivity grid, block bootstrap of daily returns for confidence intervals, Monte Carlo reshuffling of trade order for drawdown ranges, and performance split by regime.

## Reporting

Every backtest reports sample size, uncertainty ranges, and the comparison against buy-and-hold SPY, QQQ and cash. Failed strategies are written up the same way as successful ones.

## Engine

Event-driven simulator written in this repo, sharing strategy code with paper trading. Quick exploratory scans use vectorised Polars code, but nothing is accepted until it passes the event-driven run.

Built 2026-12-15:
- `trading/backtest/panel.py` builds every day's universe and indicators at once (`scripts/build_panel.py`). It is checked to match the one-day scanner exactly.
- `trading/backtest/engine.py` is the day loop: fills at the open, marks at the close, decides after the close.
- `trading/backtest/metrics.py` covers statistics, 20-day block bootstrap ranges and the Deflated Sharpe.
- `trading/backtest/costs.py` and `configs/costs.yaml` hold the cost table.
- Sanity check: buying and holding SPY through the engine gives 17.9% a year for 2017-2021, against SPY's 18.3%.

## Measured spreads (research/experiments/spread_calibration.py)

Median quoted spread, 25 random stocks per bucket on 6 dates from 2023 to 2025:

| 20-day median dollar volume | At 09:31 ET | At 12:00 ET |
|---|---|---|
| $20M-$50M | 38.6 bp | 9.3 bp |
| $50M-$200M | 32.8 bp | 7.3 bp |
| $200M-$1B | 23.8 bp | 5.8 bp |
| Over $1B | 6.7 bp | 2.4 bp |

Spreads just after the open are 3-5 times wider than at midday. The backtest fills at the open and charges half the 09:31 spread per side. Entering later in the day would be cheaper; that is a design option for future strategies.
