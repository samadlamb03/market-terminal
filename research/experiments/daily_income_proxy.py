"""Daily-income check with local daily bars only: buy-at-open, sell-at-close day trades.

No downloads, no credentials, no orders, no messages. Reads storage/bars/daily/, storage/panel/
universe.parquet and storage/assets.parquet. Rules: trading/intraday/daily_proxy.py.

Periods (fixed before looking at results):
- design:  2017-01-03 to 2022-12-30
- holdout: 2023-01-03 to the last local bar (2026-12-08)

Run: python research/experiments/daily_income_proxy.py
Writes docs/results/daily_income_proxy_summary.csv
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import polars as pl

from trading.backtest.costs import CostModel
from trading.config import REPO_ROOT
from trading.data import calendar
from trading.data.storage import read_bars
from trading.intraday import daily_proxy as dp
from trading.intraday.scorecard import scorecard

START, DESIGN_END, END = date(2017, 1, 3), date(2022, 12, 30), date(2026, 12, 8)
PERIODS = [("design", START, DESIGN_END), ("holdout", date(2023, 1, 3), END)]
EQUITY = 10_000.0


def main() -> None:
    spy = read_bars("SPY", "all").select("session", "close")
    spy_close = dict(zip(spy["session"].to_list(), spy["close"].to_list()))
    allowed = dp.top_stocks(START, END)
    stock_syms = sorted({s for v in allowed.values() for s in v})
    print(f"{len(stock_syms)} different stocks were in the daily top 20 at some point")
    panels = {"funds": dp.load_panel(dp.FUNDS), "stocks": dp.load_panel(stock_syms)}
    rows = []
    for mult in (1.0, 2.0):
        costs = CostModel.load(mult)
        for universe, panel in panels.items():
            for rule in ("every day", "gap down", "gap up"):
                ts = dp.trades(panel, rule, costs, universe, allowed if universe == "stocks" else None)
                for label, a, b in PERIODS:
                    days = calendar.sessions(a, b)
                    sub = [t for t in ts if a <= t.day <= b]
                    pnl, n = dp.daily_pnl(sub, days, EQUITY)
                    s = scorecard(days, pnl, n, EQUITY, spy_close)
                    gross = sum(t.gross for t in sub) / len(sub) if sub else float("nan")
                    net = sum(t.net for t in sub) / len(sub) if sub else float("nan")
                    rows.append({"costs": f"{mult:g}x", "universe": universe, "rule": rule, "period": label,
                                 "avg_trade_gross_bps": gross * 1e4, "avg_trade_net_bps": net * 1e4,
                                 "trade_win_rate": sum(t.net > 0 for t in sub) / len(sub) if sub else float("nan"),
                                 **s})
                    print(f"{mult:g}x {universe:6} {rule:9} {label:7} trades {s['trades']:5}  "
                          f"net/trade {net * 1e4:+6.1f} bps  up days {s['days_up']:.0%}  "
                          f"return {s['return']:+7.1%}  SPY {s['spy_return']:+7.1%}  "
                          f"worst drop {s['max_drawdown']:.1%}  PDT-breach days {s['pdt_breach_days']}")
    out = REPO_ROOT / "docs" / "results" / "daily_income_proxy_summary.csv"
    pl.DataFrame(rows).write_csv(out)
    print("wrote", out)


if __name__ == "__main__":
    main()
