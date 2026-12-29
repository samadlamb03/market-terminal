"""Strategies A (momentum breakout) and B (VWAP reversion) on 5-minute bars, with costs and the
spec's risk rules. Backtest only: no orders, no messages.

Data: storage/bars/5min/all/ (downloaded by scripts/download_5min.py), local daily bars for
liquidity and the market regime, storage/panel/universe.parquet for the daily stock list.

Universes: the 4 index funds (SPY, QQQ, IWM, DIA), and each day's 20 most-traded eligible stocks
as of the previous day (no hindsight). Each strategy is run on its own.
Periods (fixed before looking): design 2017-01-03 to 2022-12-30; holdout 2023-01-03 to 2026-12-08.
Costs: (1) the cost table (configs/costs.yaml), (2) 2x that, and (3) for the funds only, an
assumed 0.5 bp half-spread + 1 bp slippage, because the table overstates costs for SPY-class funds.

Run: python research/experiments/intraday_ab_backtest.py
Writes docs/results/intraday_ab_summary.csv and docs/results/intraday_ab_trades.csv
"""
from __future__ import annotations

import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import polars as pl

from trading.backtest.costs import CostModel
from trading.config import REPO_ROOT
from trading.data import calendar
from trading.data.storage import read_bars
from trading.intraday import context, data
from trading.intraday import portfolio as pf
from trading.intraday.daily_proxy import FUNDS, top_stocks
from trading.intraday.scorecard import scorecard
from trading.intraday.strategies import Bar, momentum_breakout, vwap_reversion

START, DESIGN_END, END = date(2017, 1, 3), date(2022, 12, 30), date(2026, 12, 8)
PERIODS = [("design", START, DESIGN_END), ("holdout", date(2023, 1, 3), END)]
EQUITY = 10_000.0
OUT = REPO_ROOT / "docs" / "results"


def day_bars(df: pl.DataFrame) -> dict[date, list[Bar]]:
    out: dict[date, list[Bar]] = {}
    cols = [df[c].to_list() for c in ("session", "minute", "o", "h", "l", "c", "v")]
    for s, m, o, h, l, c, v in zip(*cols):
        out.setdefault(s, []).append(Bar(m, o, h, l, c, v))
    return out


def adv_by_day(symbol: str) -> dict[date, float]:
    r = read_bars(symbol, "raw")
    if r is None:
        return {}
    r = r.sort("session").with_columns((pl.col("close") * pl.col("volume")).shift(1).rolling_mean(20).alias("adv"))
    return {s: a for s, a in zip(r["session"], r["adv"]) if a is not None}


def candidates() -> list[dict]:
    allowed = top_stocks(START, END)
    regime = context.regime_by_day(read_bars("SPY", "all").select("session", "close"))
    spy = day_bars(data.read("SPY"))
    spy_ctx = {d: context.spy_context(b) for d, b in spy.items()}
    days = calendar.sessions(START, END)
    want: dict[str, set[date]] = {s: set(days) for s in FUNDS}
    for d, syms in allowed.items():
        for s in syms:
            want.setdefault(s, set()).add(d)
    out = []
    t0 = time.time()
    for k, (sym, need) in enumerate(sorted(want.items()), 1):
        df = data.read(sym)
        if df is None:
            print(f"  {sym}: no 5-minute file, skipped")
            continue
        df = context.add_relative_volume(df)
        rv_all = {}
        for s, m, rv in zip(df["session"], df["minute"], df["rv"]):
            rv_all.setdefault(s, {})[m] = rv
        bars_by = day_bars(df)
        sessions = sorted(bars_by)
        adv = adv_by_day(sym)
        for i in range(1, len(sessions)):
            d = sessions[i]
            if d not in need or d not in spy_ctx or d not in adv:
                continue
            bars, prior = bars_by[d], bars_by[sessions[i - 1]]
            if len(bars) < 30:
                continue
            ok, spy_ret = spy_ctx[d]
            rv = [rv_all[d].get(b.minute) or 0.0 for b in bars]
            beats = None if sym in FUNDS else [(b.c / bars[0].o - 1) > spy_ret.get(b.minute, 0.0) for b in bars]
            universe = "funds" if sym in FUNDS else "stocks"
            a = momentum_breakout(sym, bars, prior, rel_volume=rv, beats_sector=beats,
                                  regime_ok=regime.get(d, False))
            b = vwap_reversion(sym, bars, prior, prev_close=prior[-1].c,
                               market_ok=[ok.get(x.minute, True) for x in bars])
            for c in (a, b):
                if c:
                    out.append({"day": d, "universe": universe, "cand": c, "adv": adv[d]})
        print(f"  [{k}/{len(want)}] {sym}: {len(out):,} candidates so far ({time.time() - t0:.0f}s)", flush=True)
    return out


def simulate(cands: list[dict], strategy: str, universe: str, rate_fn) -> tuple[dict, list]:
    by_day: dict[date, list[dict]] = {}
    for x in cands:
        if x["cand"].strategy == strategy and x["universe"] == universe:
            by_day.setdefault(x["day"], []).append(x)
    results, all_trades = {}, []
    for label, a, b in PERIODS:
        days = calendar.sessions(a, b)
        eq, pnl, count, skipped = EQUITY, [], [], {}
        for d in days:
            xs = by_day.get(d, [])
            rates = {x["cand"].symbol: rate_fn(x["cand"].symbol, x["adv"]) for x in xs}
            ts = pf.run_day([x["cand"] for x in xs], eq, rates, skipped)
            p = sum(t.pnl for t in ts)
            pnl.append(p)
            count.append(len(ts))
            eq += p
            all_trades += [{"period": label, "day": d, **t.__dict__} for t in ts]
        results[label] = (scorecard(days, pnl, count, EQUITY, spy_close()), skipped)
    return results, all_trades


_spy = {}


def spy_close() -> dict:
    if not _spy:
        s = read_bars("SPY", "all")
        _spy.update(zip(s["session"].to_list(), s["close"].to_list()))
    return _spy


def main() -> None:
    print("finding signals...")
    cands = candidates()
    table = CostModel.load(1.0)
    double = CostModel.load(2.0)
    cost_sets = {
        "cost table": lambda s, adv: (table.buy_rate(adv), table.sell_rate(adv)),
        "2x cost table": lambda s, adv: (double.buy_rate(adv), double.sell_rate(adv)),
        "fund-level (0.5 bp)": lambda s, adv: ((0.5 + 1.0) / 1e4, (0.5 + 1.0 + 0.3) / 1e4),
    }
    rows, keep = [], []
    for strategy in ("A", "B"):
        for universe in ("funds", "stocks"):
            for cname, fn in cost_sets.items():
                if cname.startswith("fund-level") and universe != "funds":
                    continue
                res, trades = simulate(cands, strategy, universe, fn)
                if cname == "cost table":
                    keep += [{"strategy": strategy, "universe": universe, **t} for t in trades]
                for label, (s, skipped) in res.items():
                    pt = [t for t in trades if t["period"] == label]
                    gross = [(t["exit_fill"] - t["entry_fill"]) / t["entry_fill"] for t in pt]
                    rows.append({"strategy": strategy, "universe": universe, "costs": cname, "period": label,
                                 "avg_trade_net_bps": sum(gross) / len(gross) * 1e4 if gross else float("nan"),
                                 "trade_win_rate": sum(g > 0 for g in gross) / len(gross) if gross else float("nan"),
                                 "skipped": "; ".join(f"{k} {v}" for k, v in sorted(skipped.items())), **s})
                    print(f"{strategy} {universe:6} {cname:20} {label:7} trades {s['trades']:5}  "
                          f"net/trade {rows[-1]['avg_trade_net_bps']:+6.1f} bps  up days {s['days_up']:.0%}  "
                          f"down days {s['days_down']:.0%}  yearly {s['cagr']:+.1%}  SPY {s['spy_cagr']:+.1%}  "
                          f"worst drop {s['max_drawdown']:.1%}", flush=True)
    pl.DataFrame(rows).write_csv(OUT / "intraday_ab_summary.csv")
    pl.DataFrame(keep).write_csv(OUT / "intraday_ab_trades.csv")
    print("wrote docs/results/intraday_ab_summary.csv and intraday_ab_trades.csv")


if __name__ == "__main__":
    main()
