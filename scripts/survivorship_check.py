"""Measure how much delisted-stock history the free data actually has.

Plain English: if a dataset only contains companies that still exist, any
backtest quietly skips every stock that went bankrupt or was taken over, and
results look better than reality (survivorship bias). This script samples
inactive (delisted) symbols from Alpaca and counts how many return any bars.

Run:  python scripts/survivorship_check.py --sample 200
"""
import argparse
import random
from datetime import date

import polars as pl

from trading.config import load_universe_config
from trading.data import alpaca_source as src


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=200)
    args = ap.parse_args()

    assets = src.list_assets("inactive")
    # Only delisted names from the exchanges our universe uses, with ordinary tickers
    # (the inactive list also holds CUSIP-style IDs the bars API rejects).
    major = assets.filter(pl.col("exchange").is_in(load_universe_config().exchanges)
                          & pl.col("symbol").str.contains(r"^[A-Z]{1,5}(\.[A-Z])?$"))
    print(f"Inactive assets listed: {assets.height}; on major exchanges with valid tickers: {major.height}")
    inactive = sorted(major["symbol"].to_list())
    random.seed(0)  # reproducible sample
    sample = random.sample(inactive, min(args.sample, len(inactive)))
    with_data = 0
    for i in range(0, len(sample), 100):
        df = src.fetch_daily(sample[i:i + 100], date(2016, 1, 1), None, "raw")
        with_data += df["symbol"].n_unique() if df.height else 0
    pct = 100 * with_data / len(sample)
    print(f"Sample of {len(sample)}: {with_data} returned bars ({pct:.0f}%)")
    print("Record this number in docs/DATA_SOURCES.md; backtests must quote it.")


if __name__ == "__main__":
    main()
