"""Day trades that can be tested honestly with daily bars: buy at the open, sell at the close.

Why this exists: there is no minute data on this PC yet, and downloading it needs your OK.
Daily bars do have each day's open and close, so a strategy that enters at the 9:30 open and
exits at the 4:00 close (one day trade, flat overnight) can be tested now, with costs. It
answers the first question for the daily-income goal: is there any same-day edge left after
costs in the simplest versions of strategies A (momentum) and B (reversal)?

Rules, fixed before any result was seen:
- EVERY DAY: buy at the open, sell at the close, every day (the baseline).
- GAP DOWN (B's idea, selling pressure that reverses): buy when the open is at least half of a
  typical daily move below yesterday's close. A typical move is the standard deviation of the
  last 20 daily returns.
- GAP UP (A's idea, news being priced in that continues): buy when the open is at least half
  a typical daily move above yesterday's close.
- Universes: the 4 big index funds (SPY, QQQ, IWM, DIA), and separately the 20 most-traded
  eligible stocks on the previous day (from storage/panel/universe.parquet, so no hindsight).
- Size: funds 25% of equity each; stocks 10% each, up to 10 a day (the largest gaps first).
- Costs: half-spread + slippage on each side by liquidity (configs/costs.yaml, measured on real
  9:31 quotes, which suits an open fill), SEC fee on sells, and a 2x stress test.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import polars as pl

from trading.backtest.costs import CostModel
from trading.config import STORAGE
from trading.data.storage import read_bars

FUNDS = ["SPY", "QQQ", "IWM", "DIA"]
GAP_SIGMA = 0.5
# Exchange-traded funds are recognised by their names in storage/assets.parquet.
FUND_WORDS = r"(?i)\bETF\b|\bETN\b|\bfund\b|ishares|spdr|vanguard|invesco|proshares|direxion|select sector"
FUND_WEIGHT, STOCK_WEIGHT, MAX_STOCKS, TOP_STOCKS = 0.25, 0.10, 10, 20


@dataclass
class DayTrade:
    day: date
    symbol: str
    rule: str
    gap: float
    weight: float
    gross: float          # open-to-close return
    net: float            # after both sides' costs


def load_panel(symbols: list[str]) -> pl.DataFrame:
    """Adjusted open/close plus raw dollar volume, the 20-day volatility and the gap, from local
    parquet files only."""
    frames = []
    for s in symbols:
        a, r = read_bars(s, "all"), read_bars(s, "raw")
        if a is None or r is None:
            continue
        df = (a.select("session", "open", "close").join(
            r.select("session", (pl.col("close") * pl.col("volume")).alias("dv")), on="session")
            .sort("session")
            .with_columns(pl.lit(s).alias("symbol"),
                          pl.col("close").shift(1).alias("prev_close"))
            .with_columns((pl.col("close") / pl.col("prev_close") - 1).alias("ret"))
            .with_columns(pl.col("ret").shift(1).rolling_std(20).alias("sigma"),   # up to yesterday
                          pl.col("dv").shift(1).rolling_mean(20).alias("adv"),
                          (pl.col("open") / pl.col("prev_close") - 1).alias("gap"),
                          (pl.col("close") / pl.col("open") - 1).alias("oc")))
        frames.append(df)
    return pl.concat(frames).drop_nulls(["sigma", "adv", "gap", "oc"])


def top_stocks(start: date, end: date, n: int = TOP_STOCKS) -> dict[date, list[str]]:
    """For each session, the n most-traded eligible non-fund names on the PREVIOUS session."""
    names = pl.read_parquet(STORAGE / "assets.parquet").select("symbol", "name")
    funds = names.filter(pl.col("name").str.contains(FUND_WORDS))["symbol"].to_list()
    u = (pl.scan_parquet(STORAGE / "panel" / "universe.parquet")
         .filter(pl.col("session").is_between(start, end))
         .filter(~pl.col("symbol").is_in(FUNDS + funds))
         .sort(["session", "med_dollar_volume"], descending=[False, True])
         .group_by("session", maintain_order=True).head(n).collect())
    by_day = {d: g["symbol"].to_list() for (d,), g in u.group_by("session", maintain_order=True)}
    days = sorted(by_day)
    return {days[i]: by_day[days[i - 1]] for i in range(1, len(days))}


def trades(panel: pl.DataFrame, rule: str, costs: CostModel, universe: str,
           allowed: dict[date, list[str]] | None = None) -> list[DayTrade]:
    out = []
    rows = panel.sort(["session", "symbol"]).iter_rows(named=True)
    by_day: dict[date, list[dict]] = {}
    for r in rows:
        by_day.setdefault(r["session"], []).append(r)
    for d, rs in by_day.items():
        if allowed is not None:
            ok = set(allowed.get(d, []))
            rs = [r for r in rs if r["symbol"] in ok]
        picks = []
        for r in rs:
            g, sig = r["gap"], r["sigma"]
            if rule == "every day" or (rule == "gap down" and g <= -GAP_SIGMA * sig) or \
                    (rule == "gap up" and g >= GAP_SIGMA * sig):
                picks.append(r)
        if universe == "stocks":
            picks = sorted(picks, key=lambda r: -abs(r["gap"]))[:MAX_STOCKS]
        w = FUND_WEIGHT if universe == "funds" else STOCK_WEIGHT
        for r in picks:
            net = (1 + r["oc"]) * (1 - costs.sell_rate(r["adv"])) / (1 + costs.buy_rate(r["adv"])) - 1
            out.append(DayTrade(d, r["symbol"], rule, r["gap"], w, r["oc"], net))
    return out


def daily_pnl(ts: list[DayTrade], days: list[date], start_equity: float) -> tuple[list[float], list[int]]:
    """Compound day by day: each day's trades are sized from that morning's equity."""
    by_day: dict[date, list[DayTrade]] = {}
    for t in ts:
        by_day.setdefault(t.day, []).append(t)
    eq, pnl, count = start_equity, [], []
    for d in days:
        day = by_day.get(d, [])
        p = sum(eq * t.weight * t.net for t in day)
        pnl.append(p)
        count.append(len(day))
        eq += p
    return pnl, count
