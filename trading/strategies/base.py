"""What every strategy gives the backtest engine (and, later, the paper-trading loop).

Each evening after the close the engine asks the strategy two questions:
  exits(day, bars, positions)  -> {symbol: reason} to sell at the next open
  entries(day, snap, positions, pending_exit, can_enter) -> ranked list of Entry to buy at the next open

The engine, not the strategy, decides share counts: from the stop distance (risk sizing, the
default) or from a target weight (portfolio strategies), then applies every risk cap.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import polars as pl

from trading.data import calendar


@dataclass
class Entry:
    symbol: str
    close: float                 # raw close on the decision day
    med_dv: float | None         # 20-day median dollar volume (for the cost table)
    avg_volume_20d: float | None
    reason: str
    stop_pct: float | None = None   # risk sizing: distance to the protective stop
    weight: float | None = None     # weight sizing: target fraction of equity


def entry_from_row(r: dict, reason: str, **kw) -> Entry:
    return Entry(r["symbol"], r["close"], r.get("med_dollar_volume"), r.get("avg_volume_20d"), reason, **kw)


def is_month_end(day: date) -> bool:
    """Last trading day of the month (decide after its close, trade on the 1st session of the next)."""
    return calendar.next_session(day).month != day.month


def is_week_end(day: date) -> bool:
    """Last trading day of the week (usually Friday; Thursday before a Friday holiday)."""
    return calendar.next_session(day).isocalendar()[:2] != day.isocalendar()[:2]


def row(snap: pl.DataFrame, symbol: str) -> dict | None:
    s = snap.filter(pl.col("symbol") == symbol)
    return None if s.is_empty() else s.row(0, named=True)
