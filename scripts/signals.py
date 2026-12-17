"""Strategy C signals for one day, from stored data. Proposals only: nothing is traded.

Run:  python scripts/signals.py --date 2026-12-08
Needs the universe table for that day (python scripts/universe.py --date ...).
Writes storage/signals/C_swing_momentum/<date>.json
"""
import argparse
import json
from datetime import date, timedelta

import duckdb
import polars as pl

from trading.config import STORAGE
from trading.data import earnings
from trading.features.indicators import add_standard
from trading.strategies import swing_momentum as sm

COLS = "symbol, session, open, high, low, close, volume, adj_open, adj_high, adj_low, adj_close, adj_volume"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", type=date.fromisoformat, required=True)
    day = ap.parse_args().date

    uni_path = STORAGE / "universe" / f"{day}.parquet"
    if not uni_path.exists():
        raise SystemExit(f"No universe for {day}. Run: python scripts/universe.py --date {day}")
    uni = pl.read_parquet(uni_path)
    symbols = uni.filter("eligible")["symbol"].to_list() + [sm.P.regime_symbol]
    paths = [p.as_posix() for s in symbols if (p := STORAGE / "bars/daily/adj" / f"{s}.parquet").exists()]
    # ~1.5 years of bars is enough for the 200-day average; nothing after `day` is loaded.
    bars = duckdb.sql(f"SELECT {COLS} FROM read_parquet({paths}) "
                      f"WHERE session BETWEEN DATE '{day - timedelta(days=550)}' AND DATE '{day}'").pl()
    feats = add_standard(bars)

    signals, summary = sm.generate(feats, uni, day, earnings=earnings.lookup)
    print(json.dumps(summary, indent=2, default=str))
    for s in signals:
        print(f"\n{s.symbol:6} entry {s.entry_session} open | ref {s.reference_price:.2f} | "
              f"stop {s.stop_price:.2f} (-{s.stop_distance_pct}%)\n  {s.explanation}")
    out = STORAGE / "signals" / sm.NAME / f"{day}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "signals": [s.model_dump(mode="json") for s in signals]},
                              indent=2, default=str))
    print(f"\nSaved {len(signals)} signals to {out}")


if __name__ == "__main__":
    main()
