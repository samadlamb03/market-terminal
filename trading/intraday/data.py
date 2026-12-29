"""Download and store 5-minute bars (Alpaca free plan, SIP history). Data only: this module
cannot place orders. It uses the paper keys from .env only to ask for price history.

Plain English:
- The free plan allows full-market (SIP) history as long as the most recent 15 minutes are
  not requested.
- Prices are adjusted for splits and dividends, so the days before a split compare correctly.
- Only regular-hours bars are kept (9:30-16:00 New York time).
- Files: storage/bars/5min/all/<SYMBOL>.parquet, a new folder separate from the daily data.
  A download resumes from the last stored bar.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

import polars as pl

from trading.config import STORAGE

DIR = STORAGE / "bars" / "5min" / "all"


def path(symbol: str):
    return DIR / f"{symbol.replace('/', '_')}.parquet"


def read(symbol: str) -> pl.DataFrame | None:
    p = path(symbol)
    return pl.read_parquet(p) if p.exists() else None


def _client():
    from alpaca.data.historical import StockHistoricalDataClient
    from trading.config import secrets
    s = secrets()
    s.require_alpaca()
    return StockHistoricalDataClient(s.alpaca_api_key, s.alpaca_secret_key)


def _fetch(client, symbol: str, start: date, end: date) -> pl.DataFrame:
    from alpaca.data.enums import Adjustment, DataFeed
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
    latest = datetime.now(timezone.utc) - timedelta(minutes=20)
    req = StockBarsRequest(symbol_or_symbols=symbol, timeframe=TimeFrame(5, TimeFrameUnit.Minute),
                           start=datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc),
                           end=min(datetime.combine(end, datetime.max.time(), tzinfo=timezone.utc), latest),
                           adjustment=Adjustment.ALL, feed=DataFeed.SIP)
    for attempt in range(6):
        try:
            bars = client.get_stock_bars(req).data.get(symbol, [])
            break
        except Exception as exc:
            code = getattr(exc, "status_code", None)
            if attempt == 5 or (code is not None and 400 <= code < 500 and code != 429):
                raise
            time.sleep(2 ** attempt * 3)
    if not bars:
        return pl.DataFrame()
    df = pl.DataFrame([{"ts": b.timestamp, "o": b.open, "h": b.high, "l": b.low, "c": b.close,
                        "v": b.volume} for b in bars])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    df = df.with_columns(session=ny.dt.date(),
                         minute=(ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32) - 570))
    return df.filter((pl.col("minute") >= 0) & (pl.col("minute") < 390)).select(
        "session", "minute", "o", "h", "l", "c", "v")


def download(symbol: str, start: date, end: date) -> int:
    """Fetch [start, end] in yearly pieces, append to the stored file; returns rows added."""
    old = read(symbol)
    if old is not None and len(old):
        start = max(start, old["session"].max() + timedelta(days=1))
    if start > end:
        return 0
    client = _client()
    parts, a = [], start
    while a <= end:
        b = min(end, date(a.year, 12, 31))
        part = _fetch(client, symbol, a, b)
        if len(part):
            parts.append(part)
        a = b + timedelta(days=1)
    if not parts:
        return 0
    new = pl.concat(parts)
    df = pl.concat([old, new]) if old is not None else new
    df = df.unique(["session", "minute"], keep="last").sort(["session", "minute"])
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = path(symbol).with_suffix(".tmp")
    df.write_parquet(tmp)
    tmp.replace(path(symbol))
    return len(new)
