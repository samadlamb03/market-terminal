"""Weekly experiment (2026-12-15): does checking the trend every week instead of every month help?

Run: python research/experiments/compare_weekly.py
Development 2017-2021 and validation 2022-2023 only. The 2024+ holdout was already used for the
monthly bot, so no fair final exam is left for these: any winner is weaker evidence.

Versions (4 new trials; the Deflated Sharpe counts them with the 11 earlier ones):
  T GTAA5 weekly          the bot's rules, checked every Friday
  T SPY weekly            SPY above its 200-day average, else T-bills, checked every Friday
  Rotation top-3 weekly   of the 5 funds above their averages, hold the 3 with the best ~3-month return
  Rotation top-3 monthly  same, monthly (separates "weekly" from "rotation")
Plus the monthly bot (T GTAA5) for reference.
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

OUT = STORAGE / "backtests" / "weekly"
PERIODS = {"development": (date(2017, 1, 3), date(2021, 12, 31)),
           "validation": (date(2022, 1, 3), date(2023, 12, 29))}
RISK = engine.RiskConfig(shutdown_mode="log", max_positions=6, position_limit_exempt=GTAA5 + ("BIL",))
VERSIONS = {
    "Monthly bot (GTAA5)": lambda: TrendFollowing(GTAA5),
    "GTAA5 weekly": lambda: TrendFollowing(GTAA5, frequency="week"),
    "SPY weekly": lambda: TrendFollowing(("SPY",), frequency="week"),
    "Rotation top-3 weekly": lambda: TrendFollowing(GTAA5, frequency="week", top=3),
    "Rotation top-3 monthly": lambda: TrendFollowing(GTAA5, top=3),
}


def weekly_stats(eq: pl.DataFrame) -> dict:
    w = (eq.group_by(pl.col("session").dt.truncate("1w").alias("week"), maintain_order=True)
         .agg(pl.col("equity").last()).sort("week"))
    e = np.concatenate([[engine.RiskConfig().capital], w["equity"].to_numpy()])
    r = e[1:] / e[:-1] - 1
    dollars = np.diff(e)
    return {"weeks_up": float((r > 0).mean()), "avg_week_usd": float(dollars.mean()),
            "worst_week": float(r.min()), "best_week": float(r.max())}


def prior_trials() -> list[float]:
    out = []
    c = STORAGE / "backtests" / "strategy_c" / "report.json"
    if c.exists():
        out += [v["strategy"]["sharpe"] for v in json.loads(c.read_text())["development"].values()]
    m = STORAGE / "backtests" / "compare" / "report.json"
    if m.exists():
        out += [v["strategy"]["sharpe"] for k, v in json.loads(m.read_text())["versions"].items()
                if k.endswith("| development") and not k.startswith("C v0.1")]
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    feats = load_features(engine.NEEDED).filter(pl.col("session") <= PERIODS["validation"][1])
    runs = {}
    for name, make in VERSIONS.items():
        for period, (a, b) in PERIODS.items():
            res = engine.run(feats, a, b, risk=RISK, strategy=make())
            stress = engine.run(feats, a, b, risk=RISK, strategy=make(), costs=CostModel.load(2.0))
            runs[(name, period)] = (res, stress)
            res.equity.write_parquet(OUT / f"{period}_{name.replace(' ', '_')}_equity.parquet")
            print(f"{name:24} {period:11} {res.trades.height:4} trades", flush=True)

    trials = prior_trials() + [metrics.report(runs[(n, "development")][0], feats)["strategy"]["sharpe"]
                               for n in VERSIONS if n != "Monthly bot (GTAA5)"]
    rows = []
    for (name, period), (res, stress) in runs.items():
        rep = metrics.report(res, feats, trials if period == "development" else None)
        years = rep["sessions"] / 252
        rows.append({"version": name, "period": period, "cagr": rep["strategy"]["cagr"],
                     "sharpe": rep["strategy"]["sharpe"], "max_drawdown": rep["strategy"]["max_drawdown"],
                     "trades_per_year": res.trades.height / years, "cagr_2x_costs": metrics.report(stress, feats)["strategy"]["cagr"],
                     "deflated_sharpe": rep.get("deflated_sharpe"), **weekly_stats(res.equity),
                     "spy_cagr": rep["SPY"]["cagr"], "spy_max_drawdown": rep["SPY"]["max_drawdown"]})
    table = pl.DataFrame(rows)
    table.write_parquet(OUT / "summary.parquet")
    (OUT / "summary.json").write_text(json.dumps({"trials_counted": len(trials), "rows": rows}, indent=2, default=str))
    pl.Config.set_tbl_cols(20); pl.Config.set_tbl_width_chars(260)
    show = table.with_columns([pl.col(c).round(3) for c in table.columns if table[c].dtype == pl.Float64])
    for period in PERIODS:
        print(f"\n=== {period} ===")
        print(show.filter(pl.col("period") == period).drop("period", "spy_max_drawdown"))
    print(f"\ntrials counted: {len(trials)}")


if __name__ == "__main__":
    main()
