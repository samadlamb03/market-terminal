"""Export Phase 2 progress numbers as JSON files ({rows, meta}) for the progress dashboard.

Run: .venv\\Scripts\\python.exe research\\experiments\\export_progress.py <out_dir>
Every number is computed from storage/ at run time, except the earlier reconciliation
steps, which come from past build logs (recorded in docs/DATA_SOURCES.md).
"""
import json
import sys
from pathlib import Path

import polars as pl

from trading.config import STORAGE
from trading.data import storage

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
CODE = Path(__file__).read_text()
UNIVERSE_DAY = "2026-12-08"


def dump(name, rows, inputs):
    meta = [{"label": "export_progress.py", "value": CODE, "type": "code", "lang": "python"},
            {"label": "Input", "value": inputs}]
    (out / f"{name}.json").write_text(json.dumps({"rows": rows, "meta": meta}, default=str))


# 1. Coverage: symbols with price history, active vs delisted.
assets = pl.read_parquet(STORAGE / "assets.parquet").select("symbol", "status")
have = pl.DataFrame({"symbol": [p.stem for p in (STORAGE / "bars/daily/raw").glob("*.parquet")]})
cov = have.join(assets, on="symbol", how="left").with_columns(
    pl.when(pl.col("status") == "active").then(pl.lit("Active")).otherwise(pl.lit("Delisted")).alias("group"))
dump("coverage", cov.group_by("group").len("symbols").sort("group").to_dicts(),
     "storage/bars/daily/raw, storage/assets.parquet")

# 2. Reconciliation steps. Earlier steps from past build logs; the final one recomputed now.
cmp = pl.read_parquet(STORAGE / "adjustment_vs_alpaca.parquet")
final = round(100 * (cmp["days_diff_over_0.5pct"] == 0).mean(), 1)
steps = [
    {"order": 1, "step": "First build", "pct_identical": 71.7, "fix": "Library silently capped dividend records at 1,000"},
    {"order": 2, "step": "Cap removed", "pct_identical": 91.7, "fix": "Ticker renames (BK to BNY) left dividends under old tickers"},
    {"order": 3, "step": "Renames followed", "pct_identical": 94.1, "fix": "Some 'renames' were really acquisitions"},
    {"order": 4, "step": "Final", "pct_identical": final, "fix": "Remaining disputed symbols excluded"},
]
dump("reconciliation", steps, "steps 1-3: past build logs (docs/DATA_SOURCES.md); step 4: storage/adjustment_vs_alpaca.parquet")

# 3. Universe funnel on one day.
u = pl.read_parquet(STORAGE / "universe" / f"{UNIVERSE_DAY}.parquet")
labels = {"ok_exchange": "Not on a major exchange", "ok_price": "Price under $5",
          "ok_liquidity": "Under $20M traded per day", "ok_history": "Under 1 year of history",
          "ok_data": "Disputed price history"}
funnel = [{"check": labels[c], "failed": int((~u[c]).sum())} for c in labels]
funnel.append({"check": "Eligible", "failed": int(u["eligible"].sum())})
funnel.insert(0, {"check": "Had a price that day", "failed": u.height})
dump("universe", funnel, f"storage/universe/{UNIVERSE_DAY}.parquet")

# 4. Agreement for eligible symbols, by number of mismatch days.
# Tradeable apart from the data check, so the disputed ones are counted too.
elig = u.filter(pl.all_horizontal([pl.col(c) for c in labels if c != "ok_data"])).select("symbol")
e = cmp.join(elig, on="symbol")
buckets = [("0 days", 0, 0), ("1 day", 1, 1), ("2-3 days", 2, 3), ("4-10 days", 4, 10), ("Over 10 days", 11, 10**9)]
dist = [{"order": i, "mismatch_days": b, "symbols": int(e["days_diff_over_0.5pct"].is_between(lo, hi).sum())}
        for i, (b, lo, hi) in enumerate(buckets)]
dump("agreement", dist, f"storage/adjustment_vs_alpaca.parquet, tradeable symbols on {UNIVERSE_DAY}")

# 5. International Paper: our adjusted price vs Alpaca's (spin-off bug), weekly, indexed to 100.
own = storage.read_bars("IP", "adj").select("session", "adj_close")
alp = storage.read_bars("IP", "all").select("session", pl.col("close").alias("alp"))
ip = own.join(alp, on="session").sort("session")
ip = ip.with_columns((100 * pl.col("adj_close") / ip["adj_close"][0]).round(2).alias("ours"),
                     (100 * pl.col("alp") / ip["alp"][0]).round(2).alias("alpaca"))
ip = ip.group_by_dynamic("session", every="1w").agg(pl.col("ours").last(), pl.col("alpaca").last())
dump("ip_case", ip.with_columns(pl.col("session").cast(pl.Utf8)).to_dicts(),
     "storage/bars/daily/adj/IP.parquet, storage/bars/daily/all/IP.parquet")
print("wrote", sorted(p.name for p in out.glob("*.json")))
