"""Build our own adjusted prices for every stored symbol and compare with Alpaca's.

Steps:
 1. Download splits, dividends and spin-offs since 2016 for every stored symbol.
 2. For each symbol, apply them to the RAW bars (trading/data/adjust.py).
 3. Save to storage/bars/daily/adj/ plus an event log of everything applied or skipped.
 4. Compare daily returns with Alpaca's own adjusted series (storage/bars/daily/all/).

Run:  python scripts/build_adjusted.py              (re-downloads corporate actions)
      python scripts/build_adjusted.py --cached     (reuse the saved corporate actions)
"""
import argparse
from datetime import date

import polars as pl

from trading.config import STORAGE
from trading.data import corporate_actions as ca
from trading.data import storage
from trading.data.adjust import adjust_symbol

RAW_DIR = STORAGE / "bars" / "daily" / "raw"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cached", action="store_true")
    args = ap.parse_args()

    symbols = sorted(p.stem.replace("_", "/") for p in RAW_DIR.glob("*.parquet"))
    start, end = date(2016, 1, 1), date.today()
    if args.cached and ca.PATH.exists() and ca.RENAMES_PATH.exists():
        actions, renames = ca.load(), pl.read_parquet(ca.RENAMES_PATH)
    else:
        # Ticker changes first, so events filed under old tickers (BK before BNY) are fetched too.
        renames = ca.fetch_renames(symbols, start, end)
        renames.write_parquet(ca.RENAMES_PATH)
        old_tickers = sorted(set(renames["old_symbol"]) - set(symbols))
        print(f"Renames: {renames.height}; extra old tickers to query: {len(old_tickers)}")
        actions = ca.fetch(symbols + old_tickers, start, end)
        actions.write_parquet(ca.PATH)
    print(f"Corporate actions: {actions.height} events for {actions['symbol'].n_unique()} tickers")
    print(actions.group_by("kind").len().sort("kind"))

    renamed = set(renames["new_symbol"])
    by_symbol = actions.partition_by("symbol", as_dict=True)
    needed_spins = set(actions.filter(pl.col("kind") == "spin_off")["spin_symbol"].drop_nulls())
    spin_closes = {s: storage.read_bars(s, "raw").select("session", "close")
                   for s in needed_spins if storage.read_bars(s, "raw") is not None}

    def mismatch_days(out: pl.DataFrame, alp: pl.DataFrame | None) -> int | None:
        if alp is None or alp.height < 2:
            return None
        j = (out.select("session", "adj_close").join(alp.select("session", pl.col("close").alias("a")), on="session")
             .sort("session")
             .with_columns(((pl.col("adj_close") / pl.col("adj_close").shift(1))
                            - (pl.col("a") / pl.col("a").shift(1))).abs().alias("d")))
        return int((j["d"] > 0.005).sum())

    log_rows, compare_rows, rename_choices = [], [], []
    manifest = storage.load_manifest()  # updated in memory, saved every 2,000 symbols and at the end
    for n, sym in enumerate(symbols):
        raw = storage.read_bars(sym, "raw")
        if raw is None:
            continue
        own_ev = by_symbol.get((sym,), pl.DataFrame(schema=ca.SCHEMA))
        out, log = adjust_symbol(raw, own_ev, spin_closes)
        if sym in renamed:
            # A "rename" record is either a real ticker change (BK -> BNY: follow it back) or a
            # merger filed as a rename (GNTY -> GBCI: don't). Build both and keep the version whose
            # daily returns agree better with Alpaca's adjusted series; log the choice.
            alt_out, alt_log = adjust_symbol(raw, ca.events_for(sym, actions, renames), spin_closes)
            alp_series = storage.read_bars(sym, "all")
            m_own, m_alt = mismatch_days(out, alp_series), mismatch_days(alt_out, alp_series)
            follow = m_alt is not None and m_own is not None and m_alt < m_own
            if follow:
                out, log = alt_out, alt_log
            rename_choices.append({"symbol": sym, "follow_rename": follow,
                                   "mismatch_days_own_ticker": m_own, "mismatch_days_followed": m_alt})
        storage.write_bars(out, sym, "adj", "own:raw+alpaca_corporate_actions", manifest=manifest)
        log_rows += log

        alp = storage.read_bars(sym, "all")
        if alp is not None and alp.height > 1:
            j = (out.select("session", "adj_close", "suspect")
                 .join(alp.select("session", pl.col("close").alias("alp_close")), on="session")
                 .sort("session")
                 .with_columns((pl.col("adj_close") / pl.col("adj_close").shift(1) - 1).alias("r_own"),
                               (pl.col("alp_close") / pl.col("alp_close").shift(1) - 1).alias("r_alp"))
                 .drop_nulls())
            if j.height:
                d = (j["r_own"] - j["r_alp"]).abs()
                compare_rows.append({"symbol": sym, "days": j.height, "max_ret_diff": d.max(),
                                     "days_diff_over_0.5pct": int((d > 0.005).sum()),
                                     "alp_negative": bool((j["alp_close"] <= 0).any())})
        if n % 2000 == 0:
            storage.save_manifest(manifest)
            print(f"  adjusted {n}/{len(symbols)}")
    storage.save_manifest(manifest)

    choices = pl.DataFrame(rename_choices)
    choices.write_parquet(STORAGE / "rename_choices.parquet")
    print(f"\nRenamed symbols: {choices.height}; history followed through old ticker: "
          f"{choices['follow_rename'].sum()}; treated as merger (own ticker only): "
          f"{choices.height - choices['follow_rename'].sum()}")

    log_df = pl.DataFrame(log_rows)
    log_df.write_parquet(STORAGE / "adjustment_log.parquet")
    print("\nEvent log:")
    print(log_df.with_columns(pl.col("status").str.extract(r"^(\w+(?:: [a-z ]+)?)").alias("status"))
          .group_by("kind", "status").len().sort("kind", "len", descending=[False, True]))

    cmp = pl.DataFrame(compare_rows)
    cmp.write_parquet(STORAGE / "adjustment_vs_alpaca.parquet")
    # Symbols where our adjusted returns and Alpaca's differ by >0.5% on 2+ days. We can't tell
    # which source is right without a third one, so the universe excludes them by default.
    disputed = cmp.filter(pl.col("days_diff_over_0.5pct") >= 2).select("symbol", "days_diff_over_0.5pct")
    disputed.write_parquet(STORAGE / "disputed_adjustments.parquet")
    print(f"Disputed adjustments (excluded from the universe by default): {disputed.height}")
    agree = cmp.filter(pl.col("days_diff_over_0.5pct") == 0).height
    print(f"\nOwn vs Alpaca adjusted daily returns, {cmp.height} symbols:")
    print(f"  identical within 0.5% on every day: {agree} ({100 * agree / cmp.height:.1f}%)")
    print(f"  Alpaca series with non-positive prices: {cmp['alp_negative'].sum()}")
    print("  largest disagreements:")
    print(cmp.sort("days_diff_over_0.5pct", descending=True).head(12))


if __name__ == "__main__":
    main()
