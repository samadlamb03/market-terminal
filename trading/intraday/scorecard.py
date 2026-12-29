"""The daily-income scorecard: how a day-trading strategy did day by day, not just in total.

Plain English, what it answers:
- On what share of trading days did it make money? Lose money? Not trade at all?
- What is a typical day, a bad day (worst 5%) and the worst day, in dollars?
- How many months were profitable, and what was the worst month?
- Yearly growth and worst drop from a peak, against simply holding SPY.
- How often the pattern-day-trader rule would bite: with under $25,000 in a margin account,
  more than 3 day trades in any 5 trading days is not allowed.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date
from typing import Sequence

PDT_LIMIT = 3          # day trades allowed in any rolling 5 trading days under $25k (margin account)
PDT_WINDOW = 5


def pdt_breaches(day_trades: Sequence[int]) -> int:
    """Number of days on which the rolling 5-day count of day trades goes over 3."""
    return sum(1 for i in range(len(day_trades))
               if sum(day_trades[max(0, i - PDT_WINDOW + 1):i + 1]) > PDT_LIMIT)


def _pct(xs: list[float], q: float) -> float:
    if not xs:
        return float("nan")
    s = sorted(xs)
    k = (len(s) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def scorecard(days: Sequence[date], pnl: Sequence[float], trades: Sequence[int], start_equity: float,
              spy_close: dict[date, float] | None = None) -> dict:
    """`days`: every trading day in the period, in order; `pnl`: that day's profit in dollars
    (0 on days without trades); `trades`: day trades that day."""
    n = len(days)
    if n == 0:
        return {}
    eq, peak, worst_dd, equity = [], start_equity, 0.0, start_equity
    for p in pnl:
        equity += p
        eq.append(equity)
        peak = max(peak, equity)
        worst_dd = min(worst_dd, equity / peak - 1)
    traded = [p for p, t in zip(pnl, trades) if t > 0]
    months = defaultdict(float)
    for d, p in zip(days, pnl):
        months[(d.year, d.month)] += p
    years = n / 252
    total = eq[-1] / start_equity - 1
    out = {
        "days": n, "trades": int(sum(trades)),
        "days_traded": len(traded) / n,
        "days_up": sum(1 for p in pnl if p > 0) / n,
        "days_down": sum(1 for p in pnl if p < 0) / n,
        "up_share_of_traded_days": (sum(1 for p in traded if p > 0) / len(traded)) if traded else float("nan"),
        "avg_day": sum(pnl) / n,
        "median_traded_day": _pct(traded, 0.5),
        "bad_day_5pct": _pct(traded, 0.05),
        "worst_day": min(pnl), "best_day": max(pnl),
        "months_up": sum(1 for v in months.values() if v > 0) / len(months),
        "worst_month": min(months.values()),
        "total_pnl": eq[-1] - start_equity, "return": total,
        "cagr": (1 + total) ** (1 / years) - 1 if years > 0 and total > -1 else float("nan"),
        "max_drawdown": worst_dd,
        "pdt_breach_days": pdt_breaches(trades),
    }
    if spy_close:
        first = spy_close[max(k for k in spy_close if k < days[0])] if any(k < days[0] for k in spy_close) \
            else spy_close[days[0]]
        spy_ret = spy_close[days[-1]] / first - 1
        out["spy_return"] = spy_ret
        out["spy_cagr"] = (1 + spy_ret) ** (1 / years) - 1 if years > 0 else float("nan")
    return out
