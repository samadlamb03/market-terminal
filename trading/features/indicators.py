"""Technical indicators, computed per symbol from adjusted daily bars.

Plain English: each indicator on day t uses only bars up to and including day t's close.
A strategy decides after the close and trades at the next open, so nothing here can see
the future. tests/test_features.py checks this for every column by recomputing on data
cut off at day t and requiring identical values.

Input: a long table with symbol, session, adj_open, adj_high, adj_low, adj_close, adj_volume.
Output: the same table plus one column per indicator. A value is null until there is
enough history for it (no back-filling, no guessing).
"""
from __future__ import annotations

import polars as pl

TRADING_DAYS = 252


def _by_symbol(e: pl.Expr) -> pl.Expr:
    return e.over("symbol", order_by="session")


def daily_return() -> pl.Expr:
    return _by_symbol(pl.col("adj_close") / pl.col("adj_close").shift(1) - 1)


def total_return(n: int, skip: int = 0) -> pl.Expr:
    """Return from close[t-n-skip] to close[t-skip]."""
    return _by_symbol(pl.col("adj_close").shift(skip) / pl.col("adj_close").shift(n + skip) - 1)


def sma(n: int, col: str = "adj_close") -> pl.Expr:
    return _by_symbol(pl.col(col).rolling_mean(n))


def volatility(n: int, skip: int = 0) -> pl.Expr:
    """Standard deviation of daily returns over n days ending at t-skip (not annualised)."""
    r = pl.col("adj_close") / pl.col("adj_close").shift(1) - 1
    return _by_symbol(r.shift(skip).rolling_std(n))


def atr(n: int = 14) -> pl.Expr:
    """Average true range: the typical daily price swing in dollars, including gaps."""
    prev = pl.col("adj_close").shift(1)
    tr = pl.max_horizontal(pl.col("adj_high") - pl.col("adj_low"),
                           (pl.col("adj_high") - prev).abs(),
                           (pl.col("adj_low") - prev).abs())
    return _by_symbol(tr.rolling_mean(n))


def rsi(n: int = 14) -> pl.Expr:
    """Relative strength index with Wilder smoothing, 0-100."""
    ch = pl.col("adj_close") - pl.col("adj_close").shift(1)
    gain = ch.clip(lower_bound=0).ewm_mean(alpha=1 / n, adjust=False, min_samples=n)
    loss = (-ch).clip(lower_bound=0).ewm_mean(alpha=1 / n, adjust=False, min_samples=n)
    return _by_symbol(100 - 100 / (1 + gain / loss))


def relative_volume(n: int = 20) -> pl.Expr:
    """Today's volume divided by the average of the previous n days (today excluded)."""
    return _by_symbol(pl.col("adj_volume") / pl.col("adj_volume").shift(1).rolling_mean(n))


def highest_close(n: int) -> pl.Expr:
    return _by_symbol(pl.col("adj_close").rolling_max(n))


def add_standard(df: pl.DataFrame) -> pl.DataFrame:
    """The indicator set used by the daily strategies."""
    return df.sort("symbol", "session").with_columns(
        daily_return().alias("ret_1d"),
        total_return(20).alias("ret_20d"),
        total_return(60, skip=5).alias("ret_60d_skip5"),
        total_return(231, skip=21).alias("ret_12m_skip1m"),   # classic momentum: 12 months, skip the last 1
        sma(20).alias("sma_20"),
        sma(50).alias("sma_50"),
        sma(200).alias("sma_200"),
        volatility(20).alias("vol_20d"),
        volatility(60, skip=5).alias("vol_60d_skip5"),
        atr(14).alias("atr_14"),
        rsi(14).alias("rsi_14"),
        relative_volume(20).alias("rel_volume_20d"),
        highest_close(20).alias("high_close_20d"),
    )


FEATURES = ["ret_1d", "ret_20d", "ret_60d_skip5", "ret_12m_skip1m", "sma_20", "sma_50", "sma_200", "vol_20d",
            "vol_60d_skip5", "atr_14", "rsi_14", "rel_volume_20d", "high_close_20d"]
