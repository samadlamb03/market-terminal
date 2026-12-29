"""Turn one day's candidate trades into sized trades with costs and the risk limits of
docs/RISK_MANAGEMENT.md, then into one day's profit or loss.

Plain English:
- Risk per trade: 0.25% of the day's starting equity, divided by the distance to the stop
  (plus trading costs) = number of shares. Capped at 10% of equity per position.
- At most 5 positions open at once, and no more than 100% of equity invested (no leverage).
- Daily loss stop: after closed trades lose 1% of the day's starting equity, no new entries.
- Costs per side: half the bid/ask spread plus slippage, plus the SEC fee on sells
  (trading/backtest/costs.py). Commission is $0.
- Everything is closed the same day, so each accepted trade is one day trade for the
  pattern-day-trader rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from trading.intraday.strategies import Candidate

RISK_PCT = 0.0025
MAX_POSITION = 0.10
MAX_OPEN = 5
MAX_GROSS = 1.00
DAILY_LOSS_STOP = 0.01


@dataclass
class Trade:
    symbol: str
    strategy: str
    shares: int
    entry_minute: int
    exit_minute: int
    entry_fill: float
    exit_fill: float
    pnl: float
    exit_reason: str
    reason: str


def size(c: Candidate, equity: float, buy_rate: float, sell_rate: float) -> int:
    fill = c.entry * (1 + buy_rate)
    per_share_risk = fill - c.stop + c.stop * sell_rate
    if per_share_risk <= 0:
        return 0
    by_risk = int(equity * RISK_PCT // per_share_risk)
    by_cap = int(equity * MAX_POSITION // fill)
    return max(0, min(by_risk, by_cap))


def run_day(cands: Sequence[Candidate], equity: float, rates: dict[str, tuple[float, float]],
            skipped: dict | None = None) -> list[Trade]:
    """`rates`: symbol -> (buy rate, sell rate) as fractions of price."""
    accepted: list[Trade] = []
    for c in sorted(cands, key=lambda x: (x.entry_minute, x.symbol)):
        open_now = [t for t in accepted if t.exit_minute > c.entry_minute]
        closed = [t for t in accepted if t.exit_minute <= c.entry_minute]
        why = None
        if sum(t.pnl for t in closed) <= -DAILY_LOSS_STOP * equity:
            why = "daily loss stop"
        elif len(open_now) >= MAX_OPEN:
            why = "5 positions open"
        buy, sell = rates[c.symbol]
        n = size(c, equity, buy, sell) if why is None else 0
        if why is None and n == 0:
            why = "size rounds to zero"
        gross = sum(t.shares * t.entry_fill for t in open_now)
        if why is None and gross + n * c.entry * (1 + buy) > MAX_GROSS * equity:
            why = "100% invested"
        if why:
            if skipped is not None:
                skipped[why] = skipped.get(why, 0) + 1
            continue
        ef, xf = c.entry * (1 + buy), c.exit * (1 - sell)
        accepted.append(Trade(c.symbol, c.strategy, n, c.entry_minute, c.exit_minute, ef, xf,
                              n * (xf - ef), c.exit_reason, c.reason))
    return accepted
