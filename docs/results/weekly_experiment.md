# Weekly experiment: does checking every week instead of every month help?

Run 2026-12-15 with `research/experiments/compare_weekly.py` (output in `storage/backtests/weekly/`). The user asked for a bot that trades weekly. Same engine, costs and $10,000 as before. Only 2017–2023 was available: the 2024+ holdout was already used for the monthly bot, so these results can't get a fair final exam. The Deflated Sharpe counts **15** versions tried so far.

**Verdict: no. Checking weekly did not make more money, and the monthly bot stays unchanged.**

## Development, 2017–2021

| Version | Yearly return | Worst drop | Trades/yr | Weeks up | Avg $ per week | Return at 2x costs |
|---|---|---|---|---|---|---|
| **SPY buy and hold** | **+18.3%** | −34% | | | | |
| **Monthly bot (GTAA5)** | +6.9% | **−7.9%** | 9 | 60% | +$15 | +6.0% |
| GTAA5 weekly | +4.8% | −10.9% | 21 | 59% | +$10 | +2.9% |
| SPY weekly | +12.9% | −16.7% | 2 | 61% | +$32 | +12.4% |
| Rotation top-3 weekly | +9.0% | −14.2% | 18 | 60% | +$21 | +7.3% |
| Rotation top-3 monthly | +8.1% | −15.3% | 8 | 61% | +$18 | +7.2% |

## Validation, 2022–2023

| Version | Yearly return | Worst drop | Weeks up | Avg $ per week |
|---|---|---|---|---|
| **SPY buy and hold** | +1.6% | −25% | | |
| **Monthly bot** | −0.5% | **−8.9%** | 51% | −$1 |
| GTAA5 weekly | −1.6% | −10.4% | 49% | −$3 |
| SPY weekly | −0.4% | −15.7% | 63% | −$1 |
| Rotation top-3 weekly | −2.1% | −14.5% | 51% | −$4 |
| Rotation top-3 monthly | −2.2% | −14.3% | 52% | −$4 |

## What it means

- **The same strategy checked weekly did worse:** 4.8% a year instead of 6.9%, with a deeper worst drop. The 200-day average is a slow signal. Checking it more often mostly adds trades when prices hover around the average, and each trade costs money.
- **The versions that made more in 2017–2021 (SPY weekly, rotation) did so by taking bigger drops.** They also lost more in 2022–2023. That's more risk, not more skill.
- **No version made money every week.** The best had about 6 winning weeks in 10. In 2022–2023, every version had roughly as many losing weeks as winning ones.
- **None beat simply holding SPY.** The best Deflated Sharpe was 0.51, short of the 0.95 that would count as convincing.
