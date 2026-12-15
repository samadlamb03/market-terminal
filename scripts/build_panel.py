"""Build the backtest history tables (storage/panel/) and check them against the one-day scanner.

Run: python scripts/build_panel.py
"""
import polars as pl

from trading.backtest.panel import PANEL, build_panel
from trading.config import STORAGE


def self_check() -> None:
    uni = pl.read_parquet(PANEL / "universe.parquet")
    for p in sorted((STORAGE / "universe").glob("*.parquet")):
        day = pl.read_parquet(p).filter("eligible")["symbol"].to_list()
        panel_day = uni.filter(pl.col("session") == pl.lit(p.stem).str.to_date())["symbol"].to_list()
        a, b = set(day), set(panel_day)
        status = "OK" if a == b else f"MISMATCH only-scanner={sorted(a - b)[:10]} only-panel={sorted(b - a)[:10]}"
        print(f"self-check {p.stem}: scanner {len(a)} vs panel {len(b)} -> {status}")


if __name__ == "__main__":
    build_panel()
    self_check()
