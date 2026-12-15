"""Strategy T: index trend-following (Faber 2007, "A Quantitative Approach to Tactical Asset Allocation").

Plain English: split the money equally across a few index funds. On the last trading day of
each month, check each fund: if it closed above its 200-day average, hold it; if not, move
that slice into a Treasury-bill fund (BIL). Nothing else happens between monthly checks.

The point is not to beat the stock market in good years (it usually doesn't), but to step
aside during long declines like 2008 or 2022. It is the baseline any stock-picking strategy
must beat.

Needs an exception to the 10% single-position limit, which was written for single stocks:
a broad index fund holds hundreds of companies. The engine applies it only to the funds
listed in RiskConfig.position_limit_exempt.
"""
from __future__ import annotations

from trading.strategies.base import entry_from_row, is_month_end, row

NAME = "T_trend_following"
VERSION = "0.1"
GTAA5 = ("SPY", "EFA", "IEF", "VNQ", "DBC")   # US stocks, international stocks, Treasuries, real estate, commodities


class TrendFollowing:
    def __init__(self, assets: tuple[str, ...] = GTAA5, cash: str = "BIL", average: str = "sma_200"):
        self.assets, self.cash, self.average = assets, cash, average
        self.name = f"{NAME} {VERSION} ({'+'.join(assets)})"
        self.due = False
        self.target: dict[str, float] = {}

    def _targets(self, snap) -> dict[str, float]:
        w = 1 / len(self.assets)
        t, off = {}, 0.0
        for a in self.assets:
            r = row(snap, a)
            if r is not None and r[self.average] is not None and r["adj_close"] > r[self.average]:
                t[a] = w
            else:
                off += w
        if off > 0:
            t[self.cash] = round(off, 6)
        return t

    def exits(self, day, bars, positions, snap=None):
        if snap is None or not is_month_end(day):
            return {}
        new = self._targets(snap)
        out = {}
        for sym in positions:
            if sym not in new:
                out[sym] = "monthly check: below its 200-day average, move to T-bills" if sym != self.cash \
                    else "monthly check: all funds above their averages"
            elif sym == self.cash and new[sym] != self.target.get(sym):
                out[sym] = "monthly check: resize the T-bill slice"
        self.target = new
        return out

    def entries(self, day, snap, positions, pending_exit, can_enter):
        if is_month_end(day):
            self.due = True            # targets were set by exits(), which the engine calls first
        if not self.due or not can_enter:
            return []
        self.due = False
        out = []
        for sym, w in self.target.items():
            if sym in positions and sym not in pending_exit:
                continue
            r = row(snap, sym)
            if r is not None:
                why = "T-bills for the funds below their 200-day average" if sym == self.cash \
                    else "above its 200-day average"
                out.append(entry_from_row(r, f"{why} ({w:.0%})", weight=w * 0.99))
        return out
