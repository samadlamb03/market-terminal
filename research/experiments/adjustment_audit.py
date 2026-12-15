"""Audit Alpaca's split+dividend adjusted prices against raw prices.

Plain English: adjusted price = raw price x adjustment factor. The factor should
only ever change on split days (by a clean ratio such as 4:1) or on dividend
ex-dates (by a small amount, typically under 2%). This script measures, across
every stored symbol, how often the factor does something else: goes negative,
jumps by an implied 10-90% "dividend" (often a spin-off), or moves the wrong way.

Run:  python research/experiments/adjustment_audit.py
"""
import duckdb
import polars as pl

from trading.config import STORAGE


def load(adj: str, col: str) -> pl.DataFrame:
    path = (STORAGE / "bars" / "daily" / adj / "*.parquet").as_posix()
    return duckdb.sql(f"SELECT symbol, session, close AS {col} FROM read_parquet('{path}')").pl()


def main() -> None:
    j = (load("raw", "rc").join(load("all", "ac"), on=["symbol", "session"])
         .sort("symbol", "session")
         .with_columns((pl.col("ac") / pl.col("rc")).alias("f"))
         .with_columns((pl.col("f") / pl.col("f").shift(1).over("symbol")).alias("step")))
    n_sym = j["symbol"].n_unique()

    neg = j.filter(pl.col("f") <= 0)["symbol"].unique().sort()
    print(f"Symbols audited: {n_sym}")
    print(f"Non-positive adjusted prices: {neg.len()} symbols {neg.to_list()[:20]}")

    # Going forward in time the factor rises on an ex-date: step = 1 / (1 - dividend/price).
    big = (j.filter((pl.col("step") > 1 / 0.9) & (pl.col("step") < 1 / 0.1))
           .with_columns((1 - 1 / pl.col("step")).alias("implied_dist")))
    print(f"Factor jumps implying a 10-90% distribution: {big.height} events in {big['symbol'].n_unique()} symbols")
    print(big.sort("implied_dist", descending=True).select("symbol", "session", "rc", "implied_dist").head(15))

    small = j.filter((pl.col("step") > 1.0005) & (pl.col("step") < 1 / 0.9))
    print(f"Ordinary dividend-sized steps (0.05-10%): {small.height} events in {small['symbol'].n_unique()} symbols")

    down = j.filter((pl.col("step") < 0.9995) & (pl.col("step") > 0.1))
    print(f"Factor DEcreases (not explained by a dividend): {down.height} events in {down['symbol'].n_unique()} symbols")
    print(down.sort("step").select("symbol", "session", "rc", "step").head(10))


if __name__ == "__main__":
    main()
