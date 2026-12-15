"""Backfill and incremental updates of daily bars.

Plain English:
- First run (backfill): download everything since 2016 for each symbol.
- Later runs (incremental): download only from the last stored day onward.
- Catch for adjusted prices: when a stock splits or pays a dividend, *all past*
  adjusted prices change. So on each update we re-download the last day we
  already have and compare. If the adjusted close moved, history was restated,
  and we re-download that symbol's full adjusted history instead of appending.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import polars as pl

from trading.config import STORAGE
from trading.data import alpaca_source as src
from trading.data import storage
from trading.data.validation import validate_daily

HISTORY_START = date(2016, 1, 1)
BATCH = 100  # symbols per request
RESTATE_TOLERANCE = 1e-6


def _merge(old: pl.DataFrame | None, new: pl.DataFrame) -> pl.DataFrame:
    if old is None or old.height == 0:
        return new
    return pl.concat([old, new.select(old.columns)], how="vertical").unique(
        subset=["session"], keep="last").sort("session")


def needs_full_refresh(old: pl.DataFrame | None, new: pl.DataFrame) -> bool:
    """True if a previously stored adjusted close no longer matches the source."""
    if old is None or old.height == 0 or new.height == 0:
        return False
    joined = old.select("session", "close").join(
        new.select("session", pl.col("close").alias("new_close")), on="session")
    if joined.height == 0:
        return False
    diff = ((joined["new_close"] / joined["close"]) - 1).abs().max()
    return diff is not None and diff > RESTATE_TOLERANCE


def update_symbols(symbols: list[str], root: Path = STORAGE, log=print) -> dict[str, str]:
    """Bring raw and adjusted daily bars up to date. Returns {symbol: status}."""
    status: dict[str, str] = {}
    for adjustment in ("raw", "all"):
        # Group symbols by where their download should start.
        starts: dict[date, list[str]] = {}
        existing: dict[str, pl.DataFrame | None] = {}
        for sym in symbols:
            old = storage.read_bars(sym, adjustment, root)
            existing[sym] = old
            start = HISTORY_START if old is None else old["session"].max()  # re-fetch overlap day
            starts.setdefault(start, []).append(sym)

        for start, group in starts.items():
            for i in range(0, len(group), BATCH):
                batch = group[i:i + BATCH]
                log(f"[{adjustment}] {len(batch)} symbols from {start}")
                fetched = src.fetch_daily(batch, start, None, adjustment)
                for sym in batch:
                    new = fetched.filter(pl.col("symbol") == sym) if fetched.height else pl.DataFrame()
                    old = existing[sym]
                    if new.height == 0:
                        status.setdefault(sym, "no data returned")
                        continue
                    if adjustment == "all" and needs_full_refresh(old, new):
                        log(f"  {sym}: adjusted history restated (split/dividend) - full refresh")
                        new = src.fetch_daily([sym], HISTORY_START, None, adjustment)
                        old = None
                    merged = _merge(old, new)
                    rep = validate_daily(merged)
                    storage.write_bars(merged, sym, adjustment, src.SOURCE, root)
                    status[sym] = "ok" if rep.ok else f"VALIDATION FAIL: {rep.summary()}"
    return status


def last_session_stored(root: Path = STORAGE) -> date | None:
    m = storage.load_manifest(root)
    lasts = [date.fromisoformat(v["last"]) for k, v in m.items() if k.startswith("raw/")]
    return max(lasts) if lasts else None


def yesterday() -> date:
    return date.today() - timedelta(days=1)
