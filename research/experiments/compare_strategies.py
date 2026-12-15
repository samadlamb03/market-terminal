"""Compare the free-data strategy candidates on the development and validation periods.

Run: python research/experiments/compare_strategies.py
Writes storage/backtests/compare/report.json, equity curves and trades.

Versions (each counts as a trial for the Deflated Sharpe, together with the 5 Strategy C trials):
  M v0.2 strict        monthly 12-1 momentum, 0.25% risk to a 20% emergency stop, 10% cap (spec risk rules)
  M v0.2 portfolio     same signal, 5 positions of 20% each
  M v0.2 + filter      portfolio sizing; T-bills when SPY is below its 200-day average
  M v0.2 + filter strict
  T GTAA5              5 index funds, each held only above its 200-day average, otherwise T-bills
  T SPY only           SPY above its 200-day average, otherwise T-bills
Plus Strategy C v0.1 re-run on the refactored engine, for reference.

The holdout (2024 onward) is not touched.
"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date

import numpy as np
import polars as pl

from trading.backtest import engine, metrics
from trading.backtest.costs import CostModel
from trading.backtest.panel import load_features
from trading.config import STORAGE
from trading.strategies import monthly_momentum as mm
from trading.strategies import swing_momentum as sm
from trading.strategies.trend_following import GTAA5, TrendFollowing

OUT = STORAGE / "backtests" / "compare"
PERIODS = {"development": (date(2017, 1, 3), date(2021, 12, 31)),
           "validation": (date(2022, 1, 3), date(2023, 12, 29))}
STRICT = engine.RiskConfig(shutdown_mode="log", position_limit_exempt=("BIL",))
PORTFOLIO = engine.RiskConfig(shutdown_mode="log", risk_per_trade=1.0, max_position_frac=0.20,
                              position_limit_exempt=("BIL",))
TREND = engine.RiskConfig(shutdown_mode="log", max_positions=6, position_limit_exempt=GTAA5 + ("BIL",))

VERSIONS = {
    "M v0.2 strict": (lambda: mm.MonthlyMomentum(mm.Params()), STRICT),
    "M v0.2 portfolio": (lambda: mm.MonthlyMomentum(mm.Params(sizing="weight")), PORTFOLIO),
    "M v0.2 + filter": (lambda: mm.MonthlyMomentum(mm.Params(sizing="weight", use_regime=True)), PORTFOLIO),
    "M v0.2 + filter strict": (lambda: mm.MonthlyMomentum(mm.Params(use_regime=True)), STRICT),
    "T GTAA5": (lambda: TrendFollowing(GTAA5), TREND),
    "T SPY only": (lambda: TrendFollowing(("SPY",)), TREND),
    "C v0.1 (reference)": (lambda: sm.SwingStrategy(sm.P), engine.RiskConfig(shutdown_mode="log")),
}
PRIOR_TRIALS = STORAGE / "backtests" / "strategy_c" / "report.json"


def first_drawdown(eq: pl.DataFrame, limit=0.08):
    e = eq["equity"].to_numpy()
    dd = e / np.maximum.accumulate(e) - 1
    hit = np.where(dd <= -limit)[0]
    return str(eq["session"][int(hit[0])]) if len(hit) else None


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    feats = load_features(engine.NEEDED).filter(pl.col("session") <= PERIODS["validation"][1])
    results, rows = {}, []
    for name, (make, risk) in VERSIONS.items():
        for period, (a, b) in PERIODS.items():
            res = engine.run(feats, a, b, risk=risk, strategy=make())
            stress = engine.run(feats, a, b, risk=risk, strategy=make(), costs=CostModel.load(2.0))
            results[(name, period)] = (res, stress)
            res.equity.write_parquet(OUT / f"{period}_{name.replace(' ', '_')}_equity.parquet")
            res.trades.write_parquet(OUT / f"{period}_{name.replace(' ', '_')}_trades.parquet")
            print(f"{name:24} {period:11} {res.trades.height:4} trades, final ${res.equity['equity'][-1]:,.0f}", flush=True)

    prior = json.loads(PRIOR_TRIALS.read_text())["development"] if PRIOR_TRIALS.exists() else {}
    trials = [v["strategy"]["sharpe"] for v in prior.values()]
    trials += [metrics.report(results[(n, "development")][0], feats)["strategy"]["sharpe"]
               for n in VERSIONS if not n.startswith("C v0.1")]

    report = {"trials_counted": len(trials), "versions": {}}
    for (name, period), (res, stress) in results.items():
        rep = metrics.report(res, feats, trials if period == "development" else None)
        st = metrics.report(stress, feats)["strategy"]
        years = rep["sessions"] / 252
        row = {"version": name, "period": period,
               "cagr": rep["strategy"]["cagr"], "cagr_90_low": rep["cagr_90"][0], "cagr_90_high": rep["cagr_90"][1],
               "sharpe": rep["strategy"]["sharpe"], "max_drawdown": rep["strategy"]["max_drawdown"],
               "volatility": rep["strategy"]["volatility"], "trades_per_year": rep.get("trades", 0) / years,
               "win_rate": rep.get("win_rate"), "avg_invested": rep["avg_exposure"],
               "costs_usd": rep.get("total_costs", 0.0), "cagr_2x_costs": st["cagr"],
               "deflated_sharpe": rep.get("deflated_sharpe"), "first_8pct_drawdown": first_drawdown(res.equity),
               "spy_cagr": rep["SPY"]["cagr"], "spy_sharpe": rep["SPY"]["sharpe"], "spy_max_drawdown": rep["SPY"]["max_drawdown"]}
        rows.append(row)
        report["versions"][f"{name} | {period}"] = rep | {"cagr_2x_costs": st["cagr"]}
    table = pl.DataFrame(rows)
    table.write_parquet(OUT / "summary.parquet")
    (OUT / "report.json").write_text(json.dumps(report, indent=2, default=str))
    pl.Config.set_tbl_cols(20); pl.Config.set_tbl_width_chars(250); pl.Config.set_tbl_rows(30)
    show = table.with_columns([pl.col(c).round(3) for c in table.columns if table[c].dtype == pl.Float64])
    for period in PERIODS:
        print(f"\n=== {period} ===")
        print(show.filter(pl.col("period") == period).drop("period"))
    print(f"\ntrials counted for the Deflated Sharpe: {len(trials)}")


if __name__ == "__main__":
    main()
