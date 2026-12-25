"""Backtest the options bot (rules in trading/options/rules.py) before it is switched on.

Periods (fixed before looking at any result):
- design:  2024-02-01 to 2025-06-30 (where any tuning would happen)
- holdout: 2025-07-01 to the latest session (looked at once, as the final check)
Costs: the bid/ask spreads measured in configs/options_costs.yaml, plus fixed half-spreads of
2.5%, 5% and 10% to show how much the result depends on trading costs.

Run: python research/experiments/options_backtest.py
Writes docs/results/options_backtest.md, options_trades.csv and options_equity.csv.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import polars as pl

from trading.config import REPO_ROOT
from trading.data import calendar
from trading.options import backtest as bt
from trading.options import data, rules

START = date(2024, 2, 1)
DESIGN_END = date(2025, 6, 30)
OUT = REPO_ROOT / "docs" / "results"


def main() -> None:
    end = calendar.previous_session(date.today())
    print("underlying prices...")
    adj, raw = bt.load_underlyings(START - timedelta(days=420), end)
    print("earnings filings...")
    filings = bt.load_earnings(START)
    print("contract lists...")
    contracts = {s: data.contracts(s, START + timedelta(days=25), end + timedelta(days=50)) for s in rules.UNIVERSE}
    print({s: len(c) for s, c in contracts.items()})

    spy = adj["SPY"]
    scenarios = [("measured spreads", bt.spread_model()), ("2.5% half-spread", bt.spread_model(0.025)),
                 ("5% half-spread", bt.spread_model(0.05)), ("10% half-spread", bt.spread_model(0.10))]
    rows, main_res = [], None
    for name, hs in scenarios:
        print(f"running: {name}")
        res = bt.run(START, end, adj, raw, filings, contracts, hs)
        if main_res is None:
            main_res = res
        for label, a, b in [("design", START, DESIGN_END), ("holdout", DESIGN_END + timedelta(days=1), end),
                            ("full", START, end)]:
            s = bt.summary(res, spy, a, b)
            rows.append({"costs": name, "period": label, **{k: v for k, v in s.items() if k != "exits"},
                         **{f"exit_{k}": v for k, v in s["exits"].items()}})
            print(f"  {label:8} trades {s['trades']:3}  win {s['win_rate']:.0%}  return {s['return']:+.1%}  "
                  f"SPY {s['spy_return']:+.1%}  worst drop {s['max_drawdown']:.1%}")
        print("  skipped:", dict(main_res.skipped) if res is main_res else dict(res.skipped))

    table = pl.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    table.write_csv(OUT / "options_backtest_summary.csv")
    pl.DataFrame(main_res.trades).write_csv(OUT / "options_trades.csv")
    eq = pl.DataFrame({"session": [d for d, _ in main_res.equity], "bot": [v for _, v in main_res.equity]})
    first = eq["session"][0]
    eq = eq.with_columns(pl.col("session").map_elements(lambda d: rules.SLICE * spy[d] / spy[first],
                                                        return_dtype=pl.Float64).alias("spy"))
    eq.write_csv(OUT / "options_equity.csv")
    print(table.select("costs", "period", "trades", "win_rate", "return", "spy_return", "max_drawdown"))


if __name__ == "__main__":
    main()
