"""Performance statistics for a backtest, with uncertainty ranges and benchmarks.

Plain English:
- CAGR: average yearly growth. Sharpe: return above cash per unit of volatility (yearly).
- Max drawdown: the worst fall from a previous high.
- Bootstrap range: resample the daily returns in 20-day blocks 2,000 times to see how much the
  result could differ by luck alone (90% range).
- Deflated Sharpe (Bailey & Lopez de Prado 2014): the probability the true Sharpe is above zero
  after allowing for how many variants were tried. Trying more variants raises the bar.
"""
from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np
import polars as pl

DAYS = 252
N = NormalDist()


def series_stats(returns: np.ndarray, cash: np.ndarray | None = None) -> dict:
    r = np.asarray(returns, float)
    if len(r) == 0:
        return {}
    growth = np.cumprod(1 + r)
    years = len(r) / DAYS
    excess = r - (cash if cash is not None else 0.0)
    sd = r.std(ddof=1)
    dd = growth / np.maximum.accumulate(np.concatenate([[1.0], growth]))[1:] - 1
    return {
        "total_return": growth[-1] - 1,
        "cagr": growth[-1] ** (1 / years) - 1 if years > 0 else float("nan"),
        "volatility": sd * math.sqrt(DAYS),
        "sharpe": excess.mean() / sd * math.sqrt(DAYS) if sd > 0 else float("nan"),
        "max_drawdown": dd.min(),
    }


def bootstrap(returns: np.ndarray, cash: np.ndarray, reps: int = 2000, block: int = 20, seed: int = 0) -> dict:
    r, c = np.asarray(returns, float), np.asarray(cash, float)
    n = len(r)
    rng = np.random.default_rng(seed)
    cagr, sharpe = [], []
    for _ in range(reps):
        starts = rng.integers(0, n - block, size=n // block + 1)
        idx = (starts[:, None] + np.arange(block)).ravel()[:n]
        s = series_stats(r[idx], c[idx])
        cagr.append(s["cagr"])
        sharpe.append(s["sharpe"])
    q = lambda x: (float(np.nanpercentile(x, 5)), float(np.nanpercentile(x, 95)))
    return {"cagr_90": q(cagr), "sharpe_90": q(sharpe)}


def deflated_sharpe(returns: np.ndarray, cash: np.ndarray, trial_sharpes: list[float]) -> float:
    """Probability (0-1) that the true Sharpe exceeds the best you'd expect from luck across trials."""
    ex = np.asarray(returns, float) - np.asarray(cash, float)
    t = len(ex)
    if t < 30 or ex.std(ddof=1) == 0:
        return float("nan")
    sr = ex.mean() / ex.std(ddof=1)                                  # per day
    skew = float(((ex - ex.mean()) ** 3).mean() / ex.std() ** 3)
    kurt = float(((ex - ex.mean()) ** 4).mean() / ex.std() ** 4)
    k = len(trial_sharpes)
    var = np.var(np.asarray(trial_sharpes) / math.sqrt(DAYS), ddof=1) if k > 1 else 0.0
    gamma = 0.5772156649
    sr0 = 0.0 if k <= 1 else math.sqrt(var) * ((1 - gamma) * N.inv_cdf(1 - 1 / k) + gamma * N.inv_cdf(1 - 1 / (k * math.e)))
    denom = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4 * sr ** 2))
    return N.cdf((sr - sr0) * math.sqrt(t - 1) / denom)


def trade_stats(trades: pl.DataFrame) -> dict:
    if trades.is_empty():
        return {"trades": 0}
    wins, losses = trades.filter(pl.col("pnl") > 0), trades.filter(pl.col("pnl") <= 0)
    gross_loss = -losses["pnl"].sum()
    return {
        "trades": trades.height,
        "win_rate": wins.height / trades.height,
        "avg_trade_return": trades["return"].mean(),
        "avg_win": wins["return"].mean() if wins.height else None,
        "avg_loss": losses["return"].mean() if losses.height else None,
        "profit_factor": wins["pnl"].sum() / gross_loss if gross_loss > 0 else None,
        "avg_hold_sessions": trades["held_sessions"].mean(),
        "total_costs": trades["costs"].sum(),
        "exit_reasons": dict(trades.group_by("exit_reason").len().iter_rows()),
    }


def benchmark_returns(features: pl.DataFrame, symbol: str, sessions: list) -> np.ndarray:
    s = (features.filter(pl.col("symbol") == symbol).select("session", "adj_close").sort("session")
         .with_columns((pl.col("adj_close") / pl.col("adj_close").shift(1) - 1).alias("r")))
    return (pl.DataFrame({"session": sessions}).join(s, on="session", how="left")["r"].fill_null(0.0).to_numpy())


def report(result, features: pl.DataFrame, trial_sharpes: list[float] | None = None) -> dict:
    eq = result.equity
    sessions = eq["session"].to_list()
    r = (eq["equity"] / eq["equity"].shift(1, fill_value=eq["equity"][0]) - 1).to_numpy()
    r[0] = eq["equity"][0] / 10_000 - 1 if eq.height else 0.0
    cash = benchmark_returns(features, "BIL", sessions)
    out = {"start": str(sessions[0]), "end": str(sessions[-1]), "sessions": len(sessions),
           "strategy": series_stats(r, cash), **bootstrap(r, cash),
           "avg_exposure": float(eq["exposure"].mean()),
           "days_blocked": dict(eq.drop_nulls("blocked").group_by("blocked").len().iter_rows()),
           "events": result.events, **trade_stats(result.trades)}
    for b in ["SPY", "QQQ", "BIL"]:
        out[b] = series_stats(benchmark_returns(features, b, sessions), cash)
    if trial_sharpes:
        out["deflated_sharpe"] = deflated_sharpe(r, cash, trial_sharpes)
        out["trials_counted"] = len(trial_sharpes)
    return out


def daily_returns(result) -> pl.DataFrame:
    eq = result.equity
    return eq.select("session", (pl.col("equity") / pl.col("equity").shift(1, fill_value=10_000.0) - 1).alias("r"))
