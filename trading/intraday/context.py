"""Inputs the strategies need beyond a symbol's own bars, computed without look-ahead.

- Relative volume (Strategy A): a bar's volume divided by the average volume of the same
  5-minute slot over the previous 20 sessions (today is not included in the average).
- Regime (Strategy A): not bearish = SPY's daily close was above its 200-day average
  YESTERDAY (known before today's open).
- Beats sector (Strategy A): there is no sector list on this PC, so a stock must be beating
  SPY since the open instead. Not applied to the index funds themselves.
- Market OK (Strategy B): skip bars where SPY is below its own VWAP AND lower than 30 minutes
  earlier ("trending down below its VWAP").
"""
from __future__ import annotations

from datetime import date

import polars as pl

from trading.intraday.strategies import Bar, vwap_series


def add_relative_volume(df: pl.DataFrame, n: int = 20) -> pl.DataFrame:
    """df: session, minute, v (sorted by session, minute). Adds `rv`."""
    return df.sort(["session", "minute"]).with_columns(
        (pl.col("v") / pl.col("v").shift(1).rolling_mean(n).over("minute")).alias("rv"))


def regime_by_day(spy_daily: pl.DataFrame) -> dict[date, bool]:
    """spy_daily: session, close (adjusted). True = yesterday's close above its 200-day average."""
    d = spy_daily.sort("session").with_columns(
        (pl.col("close") > pl.col("close").rolling_mean(200)).shift(1).alias("ok"))
    return {s: bool(o) for s, o in zip(d["session"], d["ok"]) if o is not None}


def spy_context(bars: list[Bar]) -> tuple[dict[int, bool], dict[int, float]]:
    """For one SPY day: minute -> market OK for B, minute -> return since the open."""
    vw = vwap_series(bars)
    ok, since_open = {}, {}
    for i, b in enumerate(bars):
        down = b.c < vw[i] and i >= 6 and b.c < bars[i - 6].c
        ok[b.minute] = not down
        since_open[b.minute] = b.c / bars[0].o - 1
    return ok, since_open
