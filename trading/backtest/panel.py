"""Daily history tables for backtesting: which symbols were tradeable each day, and their indicators.

Plain English: the live scanner (trading/universe/filters.py) answers "what was tradeable on
day X?" for one day. A backtest asks that for ~2,700 days, so this module computes the same
eight rules for every day at once, then the indicators for every symbol that was ever
tradeable. tests/test_backtest.py and build_panel's self-check confirm both give the same
answer as the one-day scanner.

Outputs (storage/panel/):
  universe.parquet  symbol, session, med_dollar_volume  (eligible rows only)
  features.parquet  bars + indicators for ever-eligible symbols and the benchmarks
"""
from __future__ import annotations

import duckdb
import polars as pl

from trading.config import STORAGE, UniverseConfig, load_universe_config
from trading.data import corporate_actions as ca
from trading.features.indicators import add_standard
from trading.universe.filters import is_leveraged_fund

PANEL = STORAGE / "panel"
BENCHMARKS = ["SPY", "QQQ", "BIL"]
# Index funds for the trend-following strategy (Faber 2007): US stocks, international stocks,
# 7-10 year Treasuries, real estate, commodities.
INDEX_FUNDS = ["SPY", "EFA", "IEF", "VNQ", "DBC"]
RAW_GLOB = (STORAGE / "bars/daily/raw/*.parquet").as_posix()


def _raw_with_liquidity(cfg: UniverseConfig) -> pl.DataFrame:
    """Every raw bar with rolling dollar volume, history length and a duplicate-bar flag (DuckDB)."""
    w = cfg.dollar_volume_window
    return duckdb.sql(f"""
        WITH b AS (SELECT symbol, session, open, high, low, close, volume FROM read_parquet('{RAW_GLOB}')),
        f AS (
          SELECT *,
            median(close * volume) OVER w AS med_dv,
            count(*) OVER w AS n_w,
            row_number() OVER (PARTITION BY symbol ORDER BY session) AS history_sessions,
            count(*) OVER (PARTITION BY session, open, high, low, close, volume) AS same_bar
          FROM b
          WINDOW w AS (PARTITION BY symbol ORDER BY session ROWS BETWEEN {w - 1} PRECEDING AND CURRENT ROW))
        SELECT symbol, session, open, high, low, close, volume, history_sessions, same_bar,
               CASE WHEN n_w = {w} THEN med_dv END AS med_dollar_volume
        FROM f
    """).pl()


def build_universe(cfg: UniverseConfig | None = None) -> pl.DataFrame:
    cfg = cfg or load_universe_config()
    raw = _raw_with_liquidity(cfg)
    assets = pl.read_parquet(STORAGE / "assets.parquet").select("symbol", "name", "exchange")
    dpath = STORAGE / "disputed_adjustments.parquet"
    disputed = pl.read_parquet(dpath)["symbol"].to_list() if dpath.exists() and cfg.exclude_disputed_adjustments else []
    renames = pl.read_parquet(ca.RENAMES_PATH) if ca.RENAMES_PATH.exists() else None

    # Rule 7 (one ticker per company), same logic as filters._unique_listing, for every day.
    dups = raw.filter(pl.col("same_bar") > 1)
    if renames is not None:
        later = renames.group_by("new_symbol").agg(pl.col("date").max().alias("became"))
        dups = dups.join(later, left_on="symbol", right_on="new_symbol", how="left")
        dups = dups.with_columns((pl.col("became") > pl.col("session")).fill_null(False).alias("_later"))
    else:
        dups = dups.with_columns(pl.lit(False).alias("_later"))
    key = ["session", "open", "high", "low", "close", "volume"]
    losers = (dups.sort("_later", "symbol").with_columns(pl.int_range(pl.len()).over(key).alias("_i"))
              .filter(pl.col("_i") > 0).select("symbol", "session"))

    out = (raw.join(assets, on="symbol", how="left")
           .join(losers.with_columns(pl.lit(True).alias("_dup")), on=["symbol", "session"], how="left")
           .filter(pl.col("exchange").is_in(cfg.exchanges)
                   & (pl.col("close") >= cfg.min_price)
                   & (pl.col("med_dollar_volume") >= cfg.min_avg_dollar_volume)
                   & (pl.col("history_sessions") >= cfg.min_history_sessions)
                   & ~pl.col("symbol").is_in(disputed)
                   & pl.col("_dup").is_null()
                   & ~is_leveraged_fund(pl.col("name")))
           .select("symbol", "session", "med_dollar_volume").sort("session", "symbol"))
    return out


def build_features(universe: pl.DataFrame, chunk: int = 400) -> pl.DataFrame:
    symbols = sorted(set(universe["symbol"].unique().to_list()) | set(BENCHMARKS) | set(INDEX_FUNDS))
    adj = STORAGE / "bars/daily/adj"
    parts = []
    for i in range(0, len(symbols), chunk):
        paths = [(adj / f"{s}.parquet").as_posix() for s in symbols[i:i + chunk] if (adj / f"{s}.parquet").exists()]
        bars = duckdb.sql(f"SELECT symbol, session, open, close, volume, adj_open, adj_high, adj_low, "
                          f"adj_close, adj_volume FROM read_parquet({paths})").pl()
        f = add_standard(bars).with_columns(
            pl.col("volume").rolling_mean(20).over("symbol", order_by="session").alias("avg_volume_20d"))
        parts.append(f)
        print(f"  features {min(i + chunk, len(symbols))}/{len(symbols)}", flush=True)
    feats = pl.concat(parts)
    return (feats.join(universe.with_columns(pl.lit(True).alias("eligible")), on=["symbol", "session"], how="left")
            .with_columns(pl.col("eligible").fill_null(False)).sort("session", "symbol"))


def build_panel() -> None:
    PANEL.mkdir(parents=True, exist_ok=True)
    uni = build_universe()
    uni.write_parquet(PANEL / "universe.parquet")
    print(f"universe rows {uni.height:,}, symbols ever eligible {uni['symbol'].n_unique():,}")
    feats = build_features(uni)
    feats.write_parquet(PANEL / "features.parquet")
    print(f"feature rows {feats.height:,}")


def load_features(columns: list[str] | None = None) -> pl.DataFrame:
    return pl.read_parquet(PANEL / "features.parquet", columns=columns)
