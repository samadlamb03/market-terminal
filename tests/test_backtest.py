"""Backtest engine tests on hand-made prices (fixtures, not market data)."""
import math
from datetime import date

import numpy as np
import polars as pl
import pytest

from trading.backtest import engine
from trading.backtest.costs import CostModel
from trading.data import calendar
from trading.features.indicators import add_standard
from trading.strategies import swing_momentum as sm

DAYS = calendar.sessions(date(2022, 1, 3), date(2023, 12, 29))
START = DAYS[300]
FREE = CostModel(buckets=((0.0, 0.0),), slippage_bps=0.0, sec_fee_bps=0.0)


def _frame(series: dict[str, np.ndarray], eligible=True) -> pl.DataFrame:
    frames = []
    for sym, closes in series.items():
        closes = np.asarray(closes, float)
        n = len(closes)
        days = DAYS[:n]
        opens = np.concatenate([[closes[0]], closes[:-1] * 1.002])   # open differs from the prior close
        frames.append(pl.DataFrame({
            "symbol": [sym] * n, "session": days, "open": opens, "close": closes, "volume": [1e6] * n,
            "adj_open": opens, "adj_high": np.maximum(opens, closes) * 1.005,
            "adj_low": np.minimum(opens, closes) * 0.995, "adj_close": closes, "adj_volume": [1e6] * n,
        }))
    f = add_standard(pl.concat(frames)).with_columns(
        pl.col("volume").rolling_mean(20).over("symbol", order_by="session").alias("avg_volume_20d"),
        pl.lit(5e7).alias("med_dollar_volume"),
        (pl.lit(eligible) & (pl.col("symbol") != "SPY")).alias("eligible"))
    return f.select(engine.NEEDED).sort("session", "symbol")


def _trend(n=len(DAYS), daily=0.003, noise=0.01, seed=0, base=50.0):
    rng = np.random.default_rng(seed)
    return base * np.exp(np.cumsum(daily + rng.normal(0, noise, n)))


def _market(**extra):
    series = {"SPY": 400 * 1.0005 ** np.arange(len(DAYS))}
    series.update({f"S{i}": _trend(seed=i, daily=0.0005 * i) for i in range(12)})
    series.update(extra)
    return _frame(series)


def test_equity_adds_up_and_fills_happen_at_next_open():
    f = _market()
    res = engine.run(f, START, DAYS[-1], costs=FREE)
    assert res.trades.height > 0
    opens = {(r["symbol"], r["session"]): r["open"] for r in f.select("symbol", "session", "open").iter_rows(named=True)}
    for t in res.trades.iter_rows(named=True):
        assert t["entry_price"] == pytest.approx(opens[(t["symbol"], t["entry"])])   # bought at that day's open
        assert t["entry"] > START
    # every buy decision is executed on the following session, never the same day
    buys = res.decisions.filter(pl.col("action") == "buy next open")
    first = buys.row(0, named=True)
    held = res.trades.filter(pl.col("symbol") == first["symbol"]).sort("entry")
    assert held["entry"][0] == calendar.next_session(first["session"])


def test_costs_reduce_pnl_by_the_model_rate():
    f = _market()
    free = engine.run(f, START, DAYS[-1], costs=FREE)
    flat = CostModel(buckets=((0.0, 10.0),), slippage_bps=0.0, sec_fee_bps=0.0)   # 10 bp per side
    paid = engine.run(f, START, DAYS[-1], costs=flat)
    t = paid.trades.row(0, named=True)
    invested = t["shares"] * t["entry_price"]
    assert t["costs"] == pytest.approx(invested * 0.001 + (invested * (1 + t["return"]) + t["costs"]) * 0.001, rel=0.02)
    assert paid.equity["equity"][-1] < free.equity["equity"][-1]


def test_position_size_follows_the_risk_rule():
    f = _market()
    res = engine.run(f, START, DAYS[-1], costs=FREE)
    d = res.decisions.filter(pl.col("action") == "buy next open").row(0, named=True)
    row = f.filter((pl.col("session") == d["session"]) & (pl.col("symbol") == d["symbol"])).row(0, named=True)
    stop_pct = 3 * row["atr_14"] / row["adj_close"]
    expected = min(math.floor(10_000 * 0.0025 / (row["close"] * stop_pct)), math.floor(1_000 / row["close"]))
    assert d["reason"].startswith(f"rank") and f"{expected} shares" in d["reason"]


def test_never_more_than_five_positions_or_any_leverage():
    res = engine.run(_market(), START, DAYS[-1], costs=FREE)
    assert res.equity["positions"].max() <= 5
    assert res.equity["cash"].min() >= 0


def test_decisions_ignore_future_bars():
    f = _market()
    cut = DAYS[450]
    full = engine.run(f, START, DAYS[-1], costs=FREE)
    part = engine.run(f.filter(pl.col("session") <= cut), START, cut, costs=FREE)
    a = full.equity.filter(pl.col("session") <= cut)
    assert a.equals(part.equity)
    da = full.decisions.filter(pl.col("session") <= cut)
    assert da.equals(part.decisions)


def test_delisted_position_is_sold_at_last_price_and_cash_adds_up():
    n = 420                                                 # the only stock: a steady riser that stops trading
    f = _frame({"SPY": 400 * 1.0005 ** np.arange(len(DAYS)),
                "GONE": _trend(n, daily=0.006, noise=0.012, seed=99)})
    hold = sm.Params(use_trend_exit=False, use_trailing_stop=False, max_hold=10_000)   # hold until it vanishes
    res = engine.run(f, START, DAYS[-1], params=hold, costs=FREE)
    last = res.trades.sort("exit").row(-1, named=True)
    assert last["exit_reason"] == "delisted (sold at last price)"
    assert last["exit"] == DAYS[n]                          # noticed on the first day without a bar
    end = res.equity.row(-1, named=True)
    assert end["positions"] == 0
    # no money created or lost: final cash = starting cash + every trade's profit
    assert end["cash"] == pytest.approx(10_000 + res.trades["pnl"].sum(), rel=1e-9)


def test_drawdown_halt_stops_new_entries():
    # Everything gaps down 80% overnight on day 380: stops can't help, so the drawdown limit must.
    gap = np.ones(len(DAYS))
    gap[380:] = 0.2
    crash = {f"S{i}": _trend(seed=i, daily=0.004) * gap for i in range(12)}
    crash["SPY"] = 400 * 1.0005 ** np.arange(len(DAYS))
    f = _frame(crash)
    res = engine.run(f, START, DAYS[-1], costs=FREE)
    assert any("halted" in e for e in res.events)
    halt_day = res.equity.filter(pl.col("blocked") == "drawdown shutdown")["session"].min()
    assert res.decisions.filter((pl.col("session") >= halt_day) & (pl.col("action") == "buy next open")).height == 0


def test_regime_off_means_no_entries():
    f = _market().with_columns(pl.when(pl.col("symbol") == "SPY").then(pl.col("sma_200") * 2)
                               .otherwise(pl.col("sma_200")).alias("sma_200"))
    res = engine.run(f, START, DAYS[-1], costs=FREE)
    assert res.trades.height == 0
    loose = engine.run(f, START, DAYS[-1], params=sm.Params(use_regime=False), costs=FREE)
    assert loose.trades.height > 0
