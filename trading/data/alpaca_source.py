"""Alpaca market data (free Basic plan).

Plain English:
- The asset list tells us every US stock/ETF Alpaca knows, its exchange and status.
- Daily bars come from the SIP feed (every US exchange combined). The free plan
  allows SIP history as long as we don't ask for the most recent 15 minutes,
  so we always stop the request 20 minutes in the past.
- We download two versions of each history:
    raw  = prices exactly as they traded (used for $5 / dollar-volume filters)
    all  = adjusted for splits and dividends (used for returns and indicators)
- Requests are batched and retried with growing waits if we hit rate limits.

This module never places orders.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

import polars as pl
from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import AssetClass, AssetStatus
from alpaca.trading.requests import GetAssetsRequest

from trading.config import secrets
from trading.data.calendar import ET

SOURCE = "alpaca:sip:daily"
ADJ = {"raw": Adjustment.RAW, "all": Adjustment.ALL}


def _clients():
    s = secrets()
    s.require_alpaca()
    data = StockHistoricalDataClient(s.alpaca_api_key, s.alpaca_secret_key)
    trading = TradingClient(s.alpaca_api_key, s.alpaca_secret_key, paper=True)  # paper=True always
    return data, trading


def list_assets(status: str = "active") -> pl.DataFrame:
    """All US equity assets with the given status ('active' or 'inactive')."""
    _, trading = _clients()
    req = GetAssetsRequest(asset_class=AssetClass.US_EQUITY,
                           status=AssetStatus.ACTIVE if status == "active" else AssetStatus.INACTIVE)
    rows = [{
        "symbol": a.symbol, "name": a.name, "exchange": str(a.exchange.value),
        "status": str(a.status.value), "tradable": a.tradable,
        "fractionable": a.fractionable, "shortable": a.shortable,
    } for a in trading.get_all_assets(req)]
    return pl.DataFrame(rows)


def fetch_daily(symbols: list[str], start: date, end: date | None, adjustment: str,
                retries: int = 5) -> pl.DataFrame:
    """Daily bars for a batch of symbols. Returns symbol, session, timestamp(UTC), OHLCV, vwap, trades."""
    data, _ = _clients()
    latest_allowed = datetime.now(timezone.utc) - timedelta(minutes=20)
    end_dt = latest_allowed if end is None else min(
        datetime.combine(end, datetime.max.time(), tzinfo=timezone.utc), latest_allowed)
    req = StockBarsRequest(
        symbol_or_symbols=symbols, timeframe=TimeFrame.Day,
        start=datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc), end=end_dt,
        adjustment=ADJ[adjustment], feed=DataFeed.SIP,
    )
    for attempt in range(retries):
        try:
            barset = data.get_stock_bars(req)
            break
        except Exception as exc:  # rate limit or network: wait and retry
            # A 4xx other than 429 (e.g. "invalid symbol") will never succeed; fail fast.
            code = getattr(exc, "status_code", None)
            if attempt == retries - 1 or (code is not None and 400 <= code < 500 and code != 429):
                raise
            wait = 2 ** attempt * 3
            print(f"  request failed ({exc.__class__.__name__}: {exc}); retrying in {wait}s")
            time.sleep(wait)

    rows = [{
        "symbol": b.symbol, "timestamp": b.timestamp, "open": b.open, "high": b.high,
        "low": b.low, "close": b.close, "volume": b.volume, "vwap": b.vwap,
        "trades": b.trade_count,
    } for bars in barset.data.values() for b in bars]
    if not rows:
        return pl.DataFrame()
    df = pl.DataFrame(rows).with_columns(pl.col("timestamp").dt.convert_time_zone("UTC"))
    # A daily bar's "session" is its New York calendar date.
    return df.with_columns(pl.col("timestamp").dt.convert_time_zone(ET).dt.date().alias("session"))
