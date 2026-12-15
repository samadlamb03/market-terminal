"""ONE-TIME final exam: Strategy T (GTAA5) on the untouched 2024+ data, with the bot's rules.

Run once, on 2026-12-15. The result is recorded in docs/results/trend_holdout.md whatever it
shows; the strategy is not changed afterwards to improve it. Do not re-run with different
settings: that would turn the holdout into more development data.
"""
from __future__ import annotations

import json
from datetime import date

import numpy as np
import polars as pl

from trading.backtest import engine, metrics
from trading.backtest.costs import CostModel
from trading.backtest.panel import load_features
from trading.config import STORAGE
from trading.strategies.trend_following import GTAA5, TrendFollowing

START = date(2024, 1, 2)
OUT = STORAGE / "backtests" / "holdout"
RISK = engine.RiskConfig(shutdown_mode="log", max_positions=6, drawdown_shutdown=0.12,
                         position_limit_exempt=GTAA5 + ("BIL",))


def first_hit(eq, limit):
    e = eq["equity"].to_numpy()
    dd = e / np.maximum.accumulate(e) - 1
    hit = np.where(dd <= -limit)[0]
    return str(eq["session"][int(hit[0])]) if len(hit) else None


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    marker = OUT / "trend_GTAA5.done"
    if marker.exists():
        raise SystemExit(f"The holdout was already used on {marker.read_text()}. Not running again.")
    feats = load_features(engine.NEEDED)
    end = feats["session"].max()
    res = engine.run(feats, START, end, risk=RISK, strategy=TrendFollowing(GTAA5))
    stress = engine.run(feats, START, end, risk=RISK, strategy=TrendFollowing(GTAA5), costs=CostModel.load(2.0))
    rep = metrics.report(res, feats)
    out = {"start": str(START), "end": str(end), "report": rep,
           "cagr_2x_costs": metrics.report(stress, feats)["strategy"]["cagr"],
           "first_8pct_drawdown": first_hit(res.equity, 0.08),
           "first_12pct_drawdown": first_hit(res.equity, 0.12),
           "final_equity": res.equity["equity"][-1], "trades": res.trades.height}
    res.equity.write_parquet(OUT / "trend_GTAA5_equity.parquet")
    res.trades.write_parquet(OUT / "trend_GTAA5_trades.parquet")
    (OUT / "trend_GTAA5_report.json").write_text(json.dumps(out, indent=2, default=str))
    marker.write_text(str(date.today()))
    yearly = res.equity.group_by(pl.col("session").dt.year().alias("year")).agg(
        pl.col("equity").last()).sort("year")
    print(json.dumps({k: v for k, v in out.items() if k != "report"}, indent=2, default=str))
    print({k: rep[k] for k in ("strategy", "SPY", "cagr_90", "avg_exposure") if k in rep})
    print(yearly)


if __name__ == "__main__":
    main()
