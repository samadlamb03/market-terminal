"""Strategy M v0.2: classic monthly momentum (Jegadeesh & Titman 1993; the "12-1" ranking).

Plain English: on the last trading day of each month, rank every tradeable stock by its
return over the past 12 months, ignoring the most recent month (which tends to reverse).
Hold the top 5. At the next monthly review, sell any holding that has dropped out of the top
10% and replace it with the best-ranked stock not yet held. Between reviews, the only sell
rule is an emergency stop: a close 20% below the purchase price.

Why it differs from v0.1 (docs/results/strategy_c_v0.1.md): v0.1's 20-day-average exit sold
85% of trades within ~5 days and its daily trading made costs larger than its profits.

Optional market filter (use_regime): at the monthly review, if SPY is below its 200-day
average, sell all stocks and hold a Treasury-bill fund (BIL) until the next review.
"""
from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from trading.strategies.base import entry_from_row, is_month_end, row

NAME = "M_monthly_momentum"
VERSION = "0.2"


@dataclass(frozen=True)
class Params:
    hold: int = 5
    keep_fraction: float = 0.10       # a holding stays while it ranks in the top 10%
    min_daily_vol: float = 0.0075     # excludes cash-like funds (see Strategy C)
    emergency_stop: float = 0.20
    use_regime: bool = False
    regime_symbol: str = "SPY"
    cash_symbol: str = "BIL"
    sizing: str = "risk"              # "risk": 0.25% risk to the emergency stop; "weight": 1/hold each


P = Params()


def rank(snap: pl.DataFrame, p: Params = P) -> pl.DataFrame:
    """Eligible stocks with a positive 12-1 month return, best first."""
    return (snap.filter(pl.col("eligible") & pl.col("ret_12m_skip1m").is_not_null()
                        & (pl.col("ret_12m_skip1m") > 0) & (pl.col("vol_60d_skip5") >= p.min_daily_vol)
                        & (pl.col("symbol") != p.cash_symbol))
            .sort("ret_12m_skip1m", descending=True)
            .with_columns(pl.int_range(1, pl.len() + 1).alias("rank")))


def bull(snap: pl.DataFrame, p: Params = P) -> bool:
    spy = row(snap, p.regime_symbol)
    return spy is not None and spy["sma_200"] is not None and spy["adj_close"] > spy["sma_200"]


class MonthlyMomentum:
    def __init__(self, p: Params = P):
        self.p = p
        self.name = f"{NAME} {VERSION}" + (" + market filter" if p.use_regime else "")
        self.due = False

    def exits(self, day, bars, positions, snap=None):
        p, out = self.p, {}
        for sym, pos in positions.items():
            b = bars.get(sym)
            if sym != p.cash_symbol and b is not None and b["adj_close"] < pos.entry_adj * (1 - p.emergency_stop):
                out[sym] = f"emergency stop (closed {p.emergency_stop:.0%} below purchase)"
        if snap is None or not is_month_end(day):
            return out
        risk_off = p.use_regime and not bull(snap, p)
        ranked = rank(snap, p)
        keep = set(ranked.head(max(p.hold, int(ranked.height * p.keep_fraction)))["symbol"])
        for sym in positions:
            if sym in out:
                continue
            if sym == p.cash_symbol:
                if not risk_off:
                    out[sym] = "monthly review: market back above its 200-day average"
            elif risk_off:
                out[sym] = "monthly review: market below its 200-day average"
            elif sym not in keep:
                out[sym] = "monthly review: no longer in the top 10% for 12-month momentum"
        return out

    def entries(self, day, snap, positions, pending_exit, can_enter):
        p = self.p
        if is_month_end(day):
            self.due = True
        if not self.due or not can_enter:
            return []
        self.due = False
        if p.use_regime and not bull(snap, p):
            cash = row(snap, p.cash_symbol)
            if cash is None or (p.cash_symbol in positions and p.cash_symbol not in pending_exit):
                return []
            return [entry_from_row(cash, "market below its 200-day average: hold T-bills", weight=0.99)]
        held = {s for s in positions if s not in pending_exit}
        out = []
        for r in rank(snap, p).iter_rows(named=True):
            if r["symbol"] in held:
                continue
            reason = f"12-month momentum rank {r['rank']} ({r['ret_12m_skip1m']:+.0%})"
            kw = {"weight": 1 / p.hold} if p.sizing == "weight" else {"stop_pct": p.emergency_stop}
            out.append(entry_from_row(r, reason, **kw))
            if len(out) >= p.hold:
                break
        return out
