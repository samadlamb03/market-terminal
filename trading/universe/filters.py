"""Point-in-time universe: which securities were eligible on a given day.

Plain English: instead of a fixed watchlist, every day we ask "which stocks and
ETFs were liquid and tradeable *as of that day*?" The answer uses only bars up
to and including that day's close, so a strategy deciding after the close (and
trading next morning) never sees the future.

Rules (configs/universe.yaml):
1. Listed on a major exchange (no OTC).
2. Last RAW close >= $5. Raw, because adjusted old prices are not what traded.
3. Median daily dollar volume (raw close x volume) over 20 sessions >= $20M.
4. At least 252 sessions of history.
5. A bar on the decision day itself (stale or halted symbols drop out).
6. Adjusted price history passed reconciliation with a second source (ok_data).
7. One row per company: duplicate history filed under a later ticker is dropped (ok_unique).
8. No leveraged or inverse funds (ok_unleveraged).

Not here: the 0.15% bid-ask spread rule. Daily bars cannot estimate spreads
that precisely (see research/experiments/spread_estimator_check.py), so the
spread is checked on real quotes at scan time instead.
"""
from __future__ import annotations

from datetime import date

import polars as pl

from trading.config import UniverseConfig

CHECKS = ["ok_exchange", "ok_price", "ok_liquidity", "ok_history", "ok_data", "ok_unique",
          "ok_unleveraged"]

# Rule 8: leveraged and inverse funds give 2x/3x or short exposure, which the risk rules forbid.
# Alpaca has no fund-type flag, so this reads the fund's name: it must look like a fund AND
# carry a leverage marker ("Direxion Daily Semiconductor Bull 3X Shares", "2x Long NVDA Daily ETF").
FUND_WORDS = r"(?i)(\b(ETF|ETN|Fund|Shares|Trust)\b|ProShares|Direxion)"
LEVERAGE_WORDS = r"(?i)(\b-?\d(\.\d+)?x\b|\bultra(pro)?\b|\bleveraged\b|\binverse\b|\bbear\b|\bbull\b|\bdaily\b|\bshort\b)"


# Bond-fund phrases that contain "short"/"ultra" but mean maturity, not short exposure:
# "Vanguard Short-Term Bond ETF", "JPMorgan Ultra-Short Income ETF". Removed before matching.
BENIGN_WORDS = r"(?i)ultra[- ]short|short[- ]?(term|duration|maturity)"


def is_leveraged_fund(name: pl.Expr) -> pl.Expr:
    cleaned = name.str.replace_all(BENIGN_WORDS, "")
    return (name.str.contains(FUND_WORDS) & cleaned.str.contains(LEVERAGE_WORDS)).fill_null(False)


def _unique_listing(snap: pl.DataFrame, day: date, renames: pl.DataFrame | None) -> pl.Series:
    """Rule 7: one company, one row. Alpaca files a renamed company's old history under the new
    ticker too, so before PRMW became PRMB (2024-11-11) both carried identical bars. Among
    symbols with identical OHLCV on `day`, keep the ticker in use that day: drop any that only
    became the name later; if still tied, keep the first alphabetically."""
    key = ["open", "high", "low", "close", "volume"]
    later = set()
    if renames is not None:
        later = set(renames.filter(pl.col("date") > day)["new_symbol"])
    s = snap.select("symbol", *key).with_columns(pl.col("symbol").is_in(list(later)).alias("_later"))
    keep = (s.sort("_later", "symbol").group_by(key, maintain_order=True)
            .agg(pl.col("symbol").first())["symbol"])
    return snap["symbol"].is_in(keep.implode())


def add_liquidity_features(raw: pl.DataFrame, cfg: UniverseConfig) -> pl.DataFrame:
    """Rolling per-symbol features, each computed only from that row and earlier rows."""
    return (
        raw.sort("symbol", "session")
        .with_columns((pl.col("close") * pl.col("volume")).alias("dollar_volume"))
        .with_columns(
            pl.col("dollar_volume").rolling_median(cfg.dollar_volume_window)
            .over("symbol").alias("med_dollar_volume"),
            pl.int_range(1, pl.len() + 1).over("symbol").alias("history_sessions"),
        )
    )


def eligible_on(raw_with_features: pl.DataFrame, assets: pl.DataFrame, day: date,
                cfg: UniverseConfig, disputed: set[str] | None = None,
                renames: pl.DataFrame | None = None) -> pl.DataFrame:
    """Eligible symbols as of `day`'s close, keeping each check's result for explanation.

    `disputed`: symbols whose adjusted price history failed reconciliation (rule 6);
    excluded when cfg.exclude_disputed_adjustments is on."""
    bad_data = list(disputed or []) if cfg.exclude_disputed_adjustments else []
    snap = raw_with_features.filter(pl.col("session") == day)  # requires a bar on `day`
    snap = snap.join(assets.select("symbol", "name", "exchange"), on="symbol", how="left")
    checks = snap.with_columns(
        pl.col("exchange").is_in(cfg.exchanges).fill_null(False).alias("ok_exchange"),
        (pl.col("close") >= cfg.min_price).alias("ok_price"),
        (pl.col("med_dollar_volume") >= cfg.min_avg_dollar_volume).fill_null(False).alias("ok_liquidity"),
        (pl.col("history_sessions") >= cfg.min_history_sessions).alias("ok_history"),
        (~pl.col("symbol").is_in(bad_data)).alias("ok_data"),
        _unique_listing(snap, day, renames).alias("ok_unique"),
        (~is_leveraged_fund(pl.col("name"))).alias("ok_unleveraged"),
    )
    return checks.with_columns(pl.all_horizontal(CHECKS).alias("eligible"))
