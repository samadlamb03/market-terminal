"""Strategy C backtest: development and validation periods (docs/BACKTESTING.md).

Run: python research/experiments/strategy_c_backtest.py
Writes storage/backtests/strategy_c/*.parquet and report.json

What it does, in order:
1. Development period (2017-2021; 2016 is warm-up for the 200-day average and 1-year history
   rule): the v0.1 strategy and the three variants listed in docs/STRATEGIES.md. Each counts
   as a trial for the Deflated Sharpe.
2. Cost stress on v0.1: 2x and 3x costs.
3. Walk-forward: for each year 2019-2021, pick the variant with the best Sharpe in the years
   before it, and record how that pick did in the year itself.
4. Validation (2022-2023): v0.1 only, run once.
5. The drawdown shutdown is run both as specified (halt) and logged-only, so we can see the
   strategy's behaviour after a shutdown would have stopped it.
The holdout (2024 onward) is NOT run here. It runs once, separately, with the user's go-ahead.
"""
from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import date

import numpy as np
import polars as pl

from trading.backtest import engine, metrics
from trading.backtest.costs import CostModel
from trading.backtest.panel import BENCHMARKS, load_features
from trading.config import STORAGE
from trading.strategies import swing_momentum as sm

OUT = STORAGE / "backtests" / "strategy_c"
DEV = (date(2017, 1, 3), date(2021, 12, 31))
VAL = (date(2022, 1, 3), date(2023, 12, 29))
BASE = sm.P
VARIANTS = {
    "v0.1": BASE,
    "fixed 20-day hold": replace(BASE, use_trend_exit=False, use_trailing_stop=False),
    "20-day lookback": replace(BASE, lookback=20, score_return="ret_20d", score_vol="vol_20d"),
    "no market filter": replace(BASE, use_regime=False),
}
LOG = engine.RiskConfig(shutdown_mode="log")


def run(name, feats, period, params, risk=LOG, cost_mult=1.0):
    t = time.time()
    res = engine.run(feats, *period, params=params, risk=risk, costs=CostModel.load(cost_mult))
    print(f"  {name}: {res.trades.height} trades, final ${res.equity['equity'][-1]:,.0f} ({time.time() - t:.0f}s)", flush=True)
    return res


def yearly(res) -> dict[int, float]:
    r = metrics.daily_returns(res)
    return {y: float((1 + g["r"]).product() - 1) for (y,), g in r.group_by(pl.col("session").dt.year())}


def yearly_sharpe(res, feats) -> dict[int, float]:
    r = metrics.daily_returns(res)
    cash = metrics.benchmark_returns(feats, "BIL", r["session"].to_list())
    r = r.with_columns(pl.Series("c", cash))
    out = {}
    for (y,), g in r.group_by(pl.col("session").dt.year()):
        ex = (g["r"] - g["c"]).to_numpy()
        out[y] = float(ex.mean() / ex.std(ddof=1) * np.sqrt(252)) if ex.std(ddof=1) > 0 else float("nan")
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    feats = load_features(engine.NEEDED).filter(pl.col("session") <= VAL[1])
    report = {"periods": {"development": [str(d) for d in DEV], "validation": [str(d) for d in VAL]}}

    print("1. Development period: v0.1 and variants (drawdown limit logged, not halting)")
    dev = {k: run(k, feats, DEV, p) for k, p in VARIANTS.items()}
    trial_sharpes = []
    for k, res in dev.items():
        s = metrics.series_stats(*_r_and_cash(res, feats))["sharpe"]
        trial_sharpes.append(s)
    report["development"] = {k: metrics.report(res, feats, trial_sharpes) for k, res in dev.items()}
    report["development_yearly_return"] = {k: yearly(res) for k, res in dev.items()}
    for k, res in dev.items():
        res.equity.write_parquet(OUT / f"dev_{k.replace(' ', '_')}_equity.parquet")
        res.trades.write_parquet(OUT / f"dev_{k.replace(' ', '_')}_trades.parquet")

    print("1b. Edge check (research only, breaks the risk rules): 5 positions of 20% each")
    full = engine.RiskConfig(shutdown_mode="log", risk_per_trade=1.0, max_position_frac=0.20)
    edge = run("v0.1 fully invested", feats, DEV, BASE, risk=full)
    trial_sharpes.append(metrics.series_stats(*_r_and_cash(edge, feats))["sharpe"])
    report["development"]["v0.1 fully invested (research only)"] = metrics.report(edge, feats, trial_sharpes)
    report["development_yearly_return"]["v0.1 fully invested (research only)"] = yearly(edge)
    # refresh the deflated Sharpe of every trial with the final trial count
    for k, res in dev.items():
        report["development"][k] = metrics.report(res, feats, trial_sharpes)

    print("2. Cost stress on v0.1")
    report["cost_stress"] = {f"{m}x": metrics.report(run(f"{m}x costs", feats, DEV, BASE, cost_mult=m), feats)
                             for m in (0, 2, 3)}

    print("3. Walk-forward variant choice")
    ys = {k: yearly_sharpe(res, feats) for k, res in dev.items()}
    yr = report["development_yearly_return"]
    wf = []
    for y in (2019, 2020, 2021):
        past = {k: np.nanmean([v for yy, v in ys[k].items() if yy < y]) for k in VARIANTS}
        pick = max(past, key=past.get)
        wf.append({"year": y, "picked": pick, "pick_return": yr[pick][y], "v0.1_return": yr["v0.1"][y]})
    report["walk_forward"] = wf

    print("4. Drawdown shutdown as specified (halt)")
    halt = run("v0.1 with halt", feats, DEV, BASE, risk=engine.RiskConfig())
    report["development_with_halt"] = metrics.report(halt, feats)

    print("5. Validation period: v0.1, once")
    val = run("validation v0.1", feats, VAL, BASE)
    report["validation"] = metrics.report(val, feats)
    val.equity.write_parquet(OUT / "validation_equity.parquet")
    val.trades.write_parquet(OUT / "validation_trades.parquet")
    val.decisions.write_parquet(OUT / "validation_decisions.parquet")

    (OUT / "report.json").write_text(json.dumps(report, indent=2, default=str))
    print(json.dumps(_summary(report), indent=2, default=str))


def _r_and_cash(res, feats):
    r = metrics.daily_returns(res)
    return r["r"].to_numpy(), metrics.benchmark_returns(feats, "BIL", r["session"].to_list())


def _summary(rep):
    pick = lambda d: {k: round(d["strategy"][k], 3) for k in ("cagr", "sharpe", "max_drawdown", "volatility")} | {
        "trades": d.get("trades"), "win_rate": round(d.get("win_rate") or 0, 3),
        "SPY_cagr": round(d["SPY"]["cagr"], 3), "SPY_sharpe": round(d["SPY"]["sharpe"], 3),
        "cagr_90": [round(x, 3) for x in d["cagr_90"]], "exposure": round(d["avg_exposure"], 2),
        "dsr": round(d["deflated_sharpe"], 3) if "deflated_sharpe" in d else None}
    return {"development": {k: pick(v) for k, v in rep["development"].items()},
            "cost_stress": {k: pick(v) for k, v in rep["cost_stress"].items()},
            "walk_forward": rep["walk_forward"],
            "halt": pick(rep["development_with_halt"]) | {"events": rep["development_with_halt"]["events"]},
            "validation": pick(rep["validation"]),
            "yearly": rep["development_yearly_return"]}


if __name__ == "__main__":
    main()
