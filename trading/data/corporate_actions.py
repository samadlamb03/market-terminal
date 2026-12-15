"""Corporate actions (splits, dividends, spin-offs) from Alpaca, in one tidy table.

Plain English: when a company splits its stock 4-for-1, pays a dividend, or
spins off a division, its share price jumps for reasons that are not a gain or
loss for the shareholder. To measure true returns we need the list of these
events. Alpaca publishes it; this module downloads and normalises it.

Output columns:
  symbol, ex_date, kind ('split' | 'cash_dividend' | 'spin_off'),
  split_ratio  (new shares per old share: 4.0 for 4:1, 1/225 for a 1:225 reverse split)
  cash         (dividend per share, in the share terms of that date)
  spin_symbol, spin_rate (new-company shares received per parent share)
"""
from __future__ import annotations

from datetime import date

import polars as pl
from alpaca.data.enums import CorporateActionsType as T
from alpaca.data.historical.corporate_actions import CorporateActionsClient
from alpaca.data.requests import CorporateActionsRequest

from trading.config import STORAGE, secrets

PATH = STORAGE / "corporate_actions.parquet"
SCHEMA = {"symbol": pl.String, "ex_date": pl.Date, "kind": pl.String, "split_ratio": pl.Float64,
          "cash": pl.Float64, "spin_symbol": pl.String, "spin_rate": pl.Float64}


def _row(**kw) -> dict:
    base = {k: None for k in SCHEMA}
    base.update(kw)
    return base


def normalise(data: dict) -> list[dict]:
    """Turn Alpaca's corporate-action objects into our flat rows."""
    rows = []
    for kind, items in data.items():
        for x in items:
            # Unit splits (a SPAC unit separating into share + warrant) are not a price
            # adjustment of the same ticker, so they are not requested or used.
            if kind in ("forward_splits", "reverse_splits"):
                if getattr(x, "old_rate", None) and getattr(x, "new_rate", None):
                    rows.append(_row(symbol=x.symbol, ex_date=x.ex_date, kind="split",
                                     split_ratio=float(x.new_rate) / float(x.old_rate)))
            elif kind == "stock_dividends":
                # e.g. a 5% stock dividend = 1.05 shares per share, which behaves like a split
                rate = getattr(x, "rate", None)
                if rate:
                    rows.append(_row(symbol=x.symbol, ex_date=x.ex_date, kind="split",
                                     split_ratio=1 + float(rate)))
            elif kind == "cash_dividends":
                rows.append(_row(symbol=x.symbol, ex_date=x.ex_date, kind="cash_dividend",
                                 cash=float(x.rate)))
            elif kind == "spin_offs":
                rows.append(_row(symbol=x.source_symbol, ex_date=x.ex_date, kind="spin_off",
                                 spin_symbol=x.new_symbol,
                                 spin_rate=float(x.new_rate) / float(x.source_rate)))
    return rows


def fetch(symbols: list[str], start: date, end: date, batch: int = 100, log=print) -> pl.DataFrame:
    s = secrets()
    s.require_alpaca()
    client = CorporateActionsClient(s.alpaca_api_key, s.alpaca_secret_key)
    rows: list[dict] = []
    for i in range(0, len(symbols), batch):
        chunk = symbols[i:i + batch]
        # limit=None matters: the library's default limit of 1,000 silently truncated
        # results, dropping every event after the first 1,000 in a batch (found 2026-12-14).
        res = client.get_corporate_actions(CorporateActionsRequest(
            symbols=chunk, start=start, end=end, limit=None,
            types=[T.FORWARD_SPLIT, T.REVERSE_SPLIT, T.STOCK_DIVIDEND,
                   T.CASH_DIVIDEND, T.SPIN_OFF]))
        got = normalise(res.data)
        if len(got) in (1000, 10000):
            # A suspiciously round count usually means a hidden cap was hit. Warn loudly
            # rather than crash, since a genuine batch could land on 1,000 by chance.
            log(f"  WARNING: batch starting {chunk[0]} returned exactly {len(got)} events; "
                "check for truncation")
        rows += got
        if i // batch % 20 == 0:
            log(f"  corporate actions: {i + len(chunk)}/{len(symbols)} symbols")
    return pl.DataFrame(rows, schema=SCHEMA).unique().sort("symbol", "ex_date")


RENAMES_PATH = STORAGE / "renames.parquet"
RENAME_SCHEMA = {"old_symbol": pl.String, "new_symbol": pl.String, "date": pl.Date}


def fetch_renames(symbols: list[str], start: date, end: date, batch: int = 100, log=print) -> pl.DataFrame:
    """Ticker changes (e.g. BK -> BNY), following chains back (DOC <- PEAK <- HCP)."""
    s = secrets()
    client = CorporateActionsClient(s.alpaca_api_key, s.alpaca_secret_key)
    seen: set[str] = set()
    todo = list(symbols)
    rows: list[dict] = []
    while todo:
        chunk_all, todo = [t for t in todo if t not in seen], []
        seen.update(chunk_all)
        for i in range(0, len(chunk_all), batch):
            res = client.get_corporate_actions(CorporateActionsRequest(
                symbols=chunk_all[i:i + batch], start=start, end=end, types=[T.NAME_CHANGE], limit=None))
            for x in res.data.get("name_changes", []):
                if x.old_symbol and x.new_symbol and x.old_symbol != x.new_symbol:
                    rows.append({"old_symbol": x.old_symbol, "new_symbol": x.new_symbol, "date": x.process_date})
                    if x.old_symbol not in seen:
                        todo.append(x.old_symbol)  # walk further back in the chain
        log(f"  renames: {len(rows)} found so far")
    df = pl.DataFrame(rows, schema=RENAME_SCHEMA)
    # The same rename is sometimes listed twice with different dates: keep the earliest.
    return df.group_by("old_symbol", "new_symbol").agg(pl.col("date").min()).sort("date")


def symbol_segments(symbol: str, renames: pl.DataFrame, max_depth: int = 10) -> list[tuple[str, date | None, date | None]]:
    """Which ticker the company traded under, and when: [(ticker, from, until), ...].

    Example for DOC: [("DOC", 2024-03-04, None), ("PEAK", 2019-11-06, 2024-03-04), ("HCP", None, 2019-11-06)].
    Events filed under "DOC" before 2024-03-04 belong to a different company and are excluded.
    """
    segments = []
    current, until = symbol, None
    for _ in range(max_depth):
        into = renames.filter((pl.col("new_symbol") == current)
                              & (pl.col("date") < until if until else pl.lit(True))).sort("date")
        if into.height == 0:
            segments.append((current, None, until))
            break
        last = into.row(-1, named=True)
        segments.append((current, last["date"], until))
        current, until = last["old_symbol"], last["date"]
    return segments


def events_for(symbol: str, actions: pl.DataFrame, renames: pl.DataFrame) -> pl.DataFrame:
    """All corporate actions for the company now trading as `symbol`, across its old tickers."""
    parts = []
    for ticker, start, until in symbol_segments(symbol, renames):
        cond = pl.col("symbol") == ticker
        if start:
            cond &= pl.col("ex_date") >= start
        if until:
            cond &= pl.col("ex_date") < until
        parts.append(actions.filter(cond))
    return pl.concat(parts).with_columns(pl.lit(symbol).alias("symbol")).sort("ex_date") if parts \
        else pl.DataFrame(schema=SCHEMA)


def load() -> pl.DataFrame:
    return pl.read_parquet(PATH) if PATH.exists() else pl.DataFrame(schema=SCHEMA)
