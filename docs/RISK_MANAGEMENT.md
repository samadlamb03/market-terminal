# Risk management specification

The risk engine is a separate module. Strategies propose; the risk engine approves, shrinks or rejects. No strategy can bypass it, and every decision is logged with its reason.

## Limits (configurable starting values, paper only)

| Limit | Value |
|---|---|
| Starting capital | $10,000 |
| Planned risk per trade | 0.25% of equity ($25 at the start) |
| Daily loss stop | 1% — no new entries for the rest of the day |
| Weekly loss stop | 3% — no new entries for the rest of the week |
| Drawdown shutdown | 8% from peak — everything stops until you manually reset |
| Single position | 10% of equity |
| Open positions | 5 |
| Gross exposure | 100%, no leverage |
| Not allowed | Short selling, options, martingale, averaging down |

These limit planned risk. Gaps can cause larger losses than planned.

## Exceptions for the index trend bot (Strategy T, approved by the user 2026-12-15)

The limits above were written for single stocks. For the paper bot that trades only broad index funds and T-bills, two rules change:

| Limit | Single stocks | Index trend bot |
|---|---|---|
| Single position | 10% of equity | 20% per index fund (SPY, EFA, IEF, VNQ, DBC); the T-bill fund (BIL) up to 100% |
| Drawdown | 8% shutdown | **8%: phone alert. 12%: automatic pause** (no orders until you send `resume`) |

Why: each fund holds hundreds of companies or bonds, so 20% in one is less concentrated than 10% in one stock. The tested strategy fell 9% in 2023, so an 8% shutdown would have stopped it during a normal dip. The daily/weekly loss stops do not apply to a strategy that trades once a month. No leverage, shorts or options, as before.

## Position sizing

```
risk budget   = equity × 0.25%
per-share risk = entry price − stop price + estimated cost per share
shares        = floor(risk budget ÷ per-share risk)
then cap at:  10% of equity, 1% of average daily volume, remaining exposure room
```

Example: equity $10,000, stock at $50, stop $2.50 lower. Budget $25 ÷ $2.50 = 10 shares, or $500 (5% of equity). If the result is zero shares, the trade is rejected.

## Additional checks before any order

- Data fresh (last bar within the expected time) and spread not abnormal.
- No duplicate order for the same signal (each order carries a unique ID).
- Maximum orders per minute.
- Sector limit: at most 2 positions in one sector.
- Correlation: reject a new position whose 60-day correlation with an existing one exceeds 0.8.
- No new swing entry within 3 trading days before earnings.
- Broker reachable and positions reconciled.

## Kill switch

A single command (and later a dashboard button) cancels all open orders and blocks new ones. The state is saved to disk so it survives a restart.

## A note for later

With $10,000, real intraday trading in a margin account has historically been restricted by the pattern day trader rule (under $25,000). That rule should be checked in its current form before any live plan. It does not affect paper trading.
