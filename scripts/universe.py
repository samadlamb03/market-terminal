"""Show which securities were eligible on a given day, and why others were not.

Run:  python scripts/universe.py --date 2024-03-15
      python scripts/universe.py                 (latest stored session)
"""
import argparse
from datetime import date

import duckdb
import polars as pl

from trading.config import STORAGE, load_universe_config
from trading.data import corporate_actions as ca
from trading.universe.filters import CHECKS, add_liquidity_features, eligible_on


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", type=date.fromisoformat)
    args = ap.parse_args()
    cfg = load_universe_config()

    raw = duckdb.sql(
        f"SELECT symbol, session, open, high, low, close, volume "
        f"FROM read_parquet('{(STORAGE / 'bars/daily/raw/*.parquet').as_posix()}')"
    ).pl()
    assets = pl.read_parquet(STORAGE / "assets.parquet")
    day = args.date or raw["session"].max()

    # Only rows up to `day` are passed in: the filter physically cannot see later data.
    feats = add_liquidity_features(raw.filter(pl.col("session") <= day), cfg)
    dpath = STORAGE / "disputed_adjustments.parquet"
    disputed = set(pl.read_parquet(dpath)["symbol"]) if dpath.exists() else set()
    renames = pl.read_parquet(ca.RENAMES_PATH) if ca.RENAMES_PATH.exists() else None
    res = eligible_on(feats, assets, day, cfg, disputed, renames)

    print(f"Universe on {day}: {res['eligible'].sum()} eligible of {res.height} with a bar that day")
    for col in CHECKS:
        print(f"  failed {col[3:]:<10} {res.height - res[col].sum()}")
    top = (res.filter("eligible").sort("med_dollar_volume", descending=True)
           .select("symbol", "close", (pl.col("med_dollar_volume") / 1e6).round(1).alias("med_$vol_M")))
    print(top.head(15))
    out = STORAGE / "universe" / f"{day}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    res.write_parquet(out)
    print(f"Saved full table to {out}")


if __name__ == "__main__":
    main()
