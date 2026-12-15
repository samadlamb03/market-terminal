"""Calibrate the backtest's spread cost table from real Alpaca SIP quotes.

Plain English: buying at the open costs about half the bid-ask spread. Daily bars can't
measure spreads (see spread_estimator_check.py), so we sample real quotes: 25 random
tradeable stocks in each liquidity bucket, on 6 dates across 2023-2025, in two 10-second
windows: just after the open (09:31 ET, when spreads are widest) and at midday (12:00 ET).
The backtest fills at the open, so it uses the 09:31 numbers.

Run: python research/experiments/spread_calibration.py
Writes storage/spread_samples.parquet and configs/costs.yaml
"""
from __future__ import annotations

import random
import time
from datetime import date, datetime, time as dtime

import polars as pl
import yaml
from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockQuotesRequest
from zoneinfo import ZoneInfo

from trading.config import REPO_ROOT as ROOT, STORAGE, secrets

ET = ZoneInfo("America/New_York")
BUCKETS = [(20e6, 50e6), (50e6, 200e6), (200e6, 1e9), (1e9, float("inf"))]
DATES = [date(2023, 3, 15), date(2023, 9, 20), date(2024, 2, 14), date(2024, 6, 28),
         date(2025, 1, 22), date(2025, 7, 16)]
WINDOWS = {"open": dtime(9, 31), "midday": dtime(12, 0)}
PER_BUCKET = 25


def bucket_label(lo, hi):
    return f"${lo / 1e6:,.0f}M+" if hi == float("inf") else f"${lo / 1e6:,.0f}M-${hi / 1e6:,.0f}M"


def main() -> None:
    s = secrets()
    client = StockHistoricalDataClient(s.alpaca_api_key, s.alpaca_secret_key)
    uni = pl.read_parquet(STORAGE / "universe" / "2024-06-28.parquet").filter("eligible")
    rng = random.Random(0)
    rows = []
    for lo, hi in BUCKETS:
        names = uni.filter(pl.col("med_dollar_volume").is_between(lo, hi, closed="left"))["symbol"].to_list()
        sample = rng.sample(names, min(PER_BUCKET, len(names)))
        for d in DATES:
            for wname, t in WINDOWS.items():
                start = datetime.combine(d, t, ET)
                req = StockQuotesRequest(symbol_or_symbols=sample, start=start,
                                         end=start.replace(second=10), feed=DataFeed.SIP)
                for attempt in range(5):
                    try:
                        q = client.get_stock_quotes(req).df
                        break
                    except Exception as e:  # rate limit or transient error
                        if "429" not in str(e) and attempt:
                            print("skip", d, wname, e)
                            q = None
                            break
                        time.sleep(2 ** attempt)
                if q is None or q.empty:
                    continue
                q = pl.from_pandas(q.reset_index()[["symbol", "bid_price", "ask_price"]])
                q = q.filter((pl.col("bid_price") > 0) & (pl.col("ask_price") > pl.col("bid_price")))
                med = q.group_by("symbol").agg(
                    (((pl.col("ask_price") - pl.col("bid_price")) /
                      ((pl.col("ask_price") + pl.col("bid_price")) / 2)).median() * 1e4).alias("spread_bps"))
                rows += [{"bucket": bucket_label(lo, hi), "date": d, "window": wname, **r}
                         for r in med.to_dicts()]
                print(f"{bucket_label(lo, hi):>14} {d} {wname:6} {med.height} symbols")
    df = pl.DataFrame(rows)
    df.write_parquet(STORAGE / "spread_samples.parquet")
    table = (df.group_by("bucket", "window")
             .agg(pl.col("spread_bps").median().alias("median"), pl.col("spread_bps").quantile(0.75).alias("p75"),
                  pl.len().alias("n")).sort("window", "bucket"))
    print(table)
    opens = {r["bucket"]: r for r in table.filter(pl.col("window") == "open").to_dicts()}
    cfg = {
        "note": "Half-spread per side, basis points, from median 09:31 ET SIP quotes "
                "(research/experiments/spread_calibration.py). Floor 1 bp.",
        "half_spread_bps": [{"min_dollar_volume": lo,
                             "bps": round(max(1.0, opens[bucket_label(lo, hi)]["median"] / 2), 2)}
                            for lo, hi in BUCKETS if bucket_label(lo, hi) in opens],
        "slippage_bps": 1.0,
        "sec_fee_bps_on_sells": 0.3,
        "commission_per_share": 0.0,
    }
    (ROOT / "configs" / "costs.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
    print((ROOT / "configs" / "costs.yaml").read_text())


if __name__ == "__main__":
    main()
