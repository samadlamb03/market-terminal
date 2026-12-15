"""Download / update daily bars for the whole discoverable universe.

Run:
  python scripts/backfill.py --symbols SPY QQQ AAPL     quick test with a few symbols
  python scripts/backfill.py                            every active asset on a major exchange (~15+ min first time)
  python scripts/backfill.py --include-inactive         also try delisted symbols (to measure survivorship gap)

Safe to re-run: it only fetches what is new, and re-downloads a symbol's
adjusted history when a split or dividend restated it.
"""
import argparse
import json

import polars as pl

from trading.config import STORAGE, load_universe_config
from trading.data import alpaca_source as src
from trading.data.ingest import update_symbols


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--include-inactive", action="store_true")
    ap.add_argument("--only-inactive", action="store_true",
                    help="with --include-inactive: update just the delisted symbols")
    args = ap.parse_args()
    cfg = load_universe_config()

    assets = src.list_assets("active")
    if args.include_inactive:
        # Delisted names, so backtests can include companies that later failed or were acquired.
        # Skip CUSIP-style IDs, and skip any ticker that an active company now uses
        # (tickers get reused; mixing two companies' prices in one file would be wrong).
        inactive = src.list_assets("inactive").filter(
            pl.col("symbol").str.contains(r"^[A-Z]{1,5}(\.[A-Z])?$")
            & ~pl.col("symbol").is_in(assets["symbol"].implode())
        ).unique(subset="symbol", keep="first")
        assets = pl.concat([assets, inactive], how="vertical")
    STORAGE.mkdir(exist_ok=True)
    assets.write_parquet(STORAGE / "assets.parquet")
    print(f"Asset list: {assets.height} symbols saved")

    if args.symbols:
        symbols = [s.upper() for s in args.symbols]
    else:
        # First-pass filter on exchange only; price/liquidity filters need the bars.
        pool = assets.filter(pl.col("status") == "inactive") if args.only_inactive else assets
        symbols = pool.filter(pl.col("exchange").is_in(cfg.exchanges))["symbol"].to_list()
    print(f"Updating {len(symbols)} symbols")

    status = update_symbols(symbols)
    counts: dict[str, int] = {}
    for v in status.values():
        key = v if not v.startswith("VALIDATION FAIL") else "validation fail"
        counts[key] = counts.get(key, 0) + 1
    print("Result:", json.dumps(counts, indent=1))
    for sym, v in status.items():
        if v.startswith("VALIDATION FAIL"):
            print("  ", v)


if __name__ == "__main__":
    main()
