"""Measure today's bid/ask spreads on the options the bot would trade, to use as backtest costs.

Alpaca has no free history of option quotes, so this is the best free estimate: the current
indicative quotes for every universe name, contracts 30-45 days out with strikes within 5% of
the stock price. Result: configs/options_costs.yaml (half-spread as a share of the mid price,
by option price bucket). Run: python research/experiments/options_spread_calibration.py
"""
from __future__ import annotations

import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import yaml

from trading.config import REPO_ROOT
from trading.data.alpaca_source import fetch_daily
from trading.options import data, rules

BUCKETS = [(0.0, 0.50), (0.50, 1.00), (1.00, 2.00), (2.00, 1e9)]


def main() -> None:
    today = date.today()
    px = fetch_daily(rules.UNIVERSE, today - timedelta(days=10), None, "raw")
    last = {s: px.filter(px["symbol"] == s)["close"][-1] for s in rules.UNIVERSE if s in set(px["symbol"])}
    samples = {b: [] for b in BUCKETS}
    per_name = {}
    for sym, price in last.items():
        snaps = data.snapshots(sym, today + timedelta(days=rules.MIN_DTE), today + timedelta(days=rules.MAX_DTE))
        rows = []
        for occ, s in snaps.items():
            q = s.get("latestQuote") or {}
            bid, ask = q.get("bp", 0), q.get("ap", 0)
            strike = int(occ[-8:]) / 1000
            if bid <= 0 or ask <= bid or abs(strike / price - 1) > 0.05:
                continue
            mid = (bid + ask) / 2
            half = (ask - bid) / 2 / mid
            rows.append(half)
            for b in BUCKETS:
                if b[0] <= mid < b[1]:
                    samples[b].append(half)
        if rows:
            per_name[sym] = (len(rows), statistics.median(rows))
            print(f"{sym:5} ${price:8.2f}  {len(rows):3} quotes  median half-spread {statistics.median(rows):.1%}")
    table = []
    for b in BUCKETS:
        if samples[b]:
            table.append({"max_mid": None if b[1] > 1e8 else b[1], "half_spread": round(statistics.median(samples[b]), 4),
                          "quotes": len(samples[b])})
            print(f"mid ${b[0]:.2f}-{b[1]:.2f}: {len(samples[b])} quotes, median half-spread {statistics.median(samples[b]):.1%}")
    out = {"note": (f"Median half-spread as a share of the mid price, from Alpaca indicative quotes on {today}, "
                    "contracts 30-45 days out, strikes within 5% of the stock. Indicative quotes are an "
                    "estimate of the real market; treat as approximate."),
           "measured_on": str(today), "half_spread_by_mid": table,
           "fee_per_contract_per_side": rules.FEE_PER_CONTRACT,
           "per_symbol_median": {k: round(v[1], 4) for k, v in per_name.items()}}
    (REPO_ROOT / "configs" / "options_costs.yaml").write_text(yaml.safe_dump(out, sort_keys=False))
    print("wrote configs/options_costs.yaml")


if __name__ == "__main__":
    main()
