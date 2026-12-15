"""Data quality checks for daily bars.

Plain English: before any strategy sees a price, we check it makes sense.
Problems are *reported*, not silently fixed. A missing day is never filled in
with zero volume or a copied price; it is recorded as a gap.

Expected columns: symbol, session (date), open, high, low, close, volume.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import polars as pl

from trading.data import calendar

# A daily move bigger than this is flagged for a human to look at (it may be real:
# earnings, biotech news). Flagged rows are kept, not deleted.
EXTREME_MOVE = 0.5


@dataclass
class ValidationReport:
    symbol: str
    rows: int
    duplicates: int = 0
    bad_ohlc: int = 0
    non_positive_price: int = 0
    negative_volume: int = 0
    non_session_dates: int = 0
    missing_sessions: list[date] = field(default_factory=list)
    extreme_moves: list[date] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Hard failures only. Missing sessions and extreme moves are warnings."""
        return not (self.duplicates or self.bad_ohlc or self.non_positive_price
                    or self.negative_volume or self.non_session_dates)

    def summary(self) -> str:
        parts = [f"{self.symbol}: {self.rows} rows"]
        for name in ("duplicates", "bad_ohlc", "non_positive_price", "negative_volume", "non_session_dates"):
            if getattr(self, name):
                parts.append(f"{name}={getattr(self, name)}")
        if self.missing_sessions:
            parts.append(f"missing_sessions={len(self.missing_sessions)}")
        if self.extreme_moves:
            parts.append(f"extreme_moves={len(self.extreme_moves)}")
        return ", ".join(parts) + ("" if self.ok else "  [FAIL]")


def validate_daily(df: pl.DataFrame) -> ValidationReport:
    """Check one symbol's daily bars."""
    symbol = df["symbol"][0] if df.height else "?"
    rep = ValidationReport(symbol=symbol, rows=df.height)
    if df.height == 0:
        return rep

    rep.duplicates = df.height - df["session"].n_unique()

    # High must be the highest price of the day, low the lowest.
    rep.bad_ohlc = df.filter(
        (pl.col("high") < pl.max_horizontal("open", "close", "low"))
        | (pl.col("low") > pl.min_horizontal("open", "close", "high"))
    ).height
    rep.non_positive_price = df.filter(
        pl.min_horizontal("open", "high", "low", "close") <= 0
    ).height
    rep.negative_volume = df.filter(pl.col("volume") < 0).height

    days = df.sort("session")["session"].to_list()
    expected = calendar.sessions(days[0], days[-1])
    expected_set, have = set(expected), set(days)
    rep.non_session_dates = len(have - expected_set)
    # Gaps can be genuine (trading halts, a stock suspended) or a data problem.
    # Either way we record them; we never invent the missing bar.
    rep.missing_sessions = sorted(expected_set - have)

    moves = (
        df.sort("session")
        .with_columns((pl.col("close") / pl.col("close").shift(1) - 1).abs().alias("move"))
        .filter(pl.col("move") > EXTREME_MOVE)
    )
    rep.extreme_moves = moves["session"].to_list()
    return rep
