"""Monthly momentum (M v0.2) and trend-following (T) tests on hand-made prices (fixtures, not market data)."""
from dataclasses import replace
from datetime import date

import numpy as np
import polars as pl
import pytest

from trading.backtest import engine
from trading.backtest.costs import CostModel
from trading.data import calendar
from trading.features.indicators import add_standard
from trading.strategies import monthly_momentum as mm
from trading.strategies.base import is_month_end
from trading.strategies.trend_following import TrendFollowing

DAYS = calendar.sessions(date(2021, 1, 4), date(2023, 12, 29))
START = DAYS[300]
FREE = CostModel(buckets=((0.0, 0.0),), slippage_bps=0.0, sec_fee_bps=0.0)
PORTFOLIO = engine.RiskConfig(shutdown_mode="log", risk_per_trade=1.0, max_position_frac=0.20)


def _frame(series: dict[str, np.ndarray]) -> pl.DataFrame:
    frames = []
    for sym, closes in series.items():
        closes = np.asarray(closes, float)
        n = len(closes)
        opens = np.concatenate([[closes[0]], closes[:-1]])
        frames.append(pl.DataFrame({
            "symbol": [sym] * n, "session": DAYS[:n], "open": opens, "close": closes, "volume": [1e6] * n,
            "adj_open": opens, "adj_high": np.maximum(opens, closes) * 1.005,
            "adj_low": np.minimum(opens, closes) * 0.995, "adj_close": closes, "adj_volume": [1e6] * n}))
    f = add_standard(pl.concat(frames)).with_columns(
        pl.col("volume").rolling_mean(20).over("symbol", order_by="session").alias("avg_volume_20d"),
        pl.lit(5e7).alias("med_dollar_volume"),
        (~pl.col("symbol").is_in(["SPY", "BIL", "EFA", "IEF"])).alias("eligible"))
    cols = list(dict.fromkeys(engine.NEEDED + ["ret_12m_skip1m"]))
    return f.select(cols).sort("session", "symbol")


def _walk(daily, seed, noise=0.012, n=len(DAYS), base=50.0):
    rng = np.random.default_rng(seed)
    return base * np.exp(np.cumsum(daily + rng.normal(0, noise, n)))


def _stocks(k=15):
    return {f"S{i:02d}": _walk(-0.001 + 0.00025 * i, seed=i) for i in range(k)}   # S14 strongest


def _flat(n=len(DAYS), daily=0.0004):
    return 100 * (1 + daily) ** np.arange(n)


def test_month_end_detection():
    assert is_month_end(date(2023, 6, 30)) and not is_month_end(date(2023, 6, 29))
    assert is_month_end(date(2023, 3, 31))
    assert is_month_end(date(2023, 12, 29))          # last session of 2023


def test_momentum_trades_only_after_month_ends():
    f = _frame({"SPY": _flat(), "BIL": _flat(daily=0.0001), **_stocks()})
    res = engine.run(f, START, DAYS[-1], risk=PORTFOLIO, costs=FREE,
                     strategy=mm.MonthlyMomentum(mm.Params(sizing="weight")))
    buys = res.decisions.filter(pl.col("action") == "buy next open")
    assert buys.height > 0
    blocked = set(res.equity.filter(pl.col("blocked").is_not_null())["session"])
    # buys happen after a month-end close, or the day after a month-end whose buys a loss stop delayed
    assert all(is_month_end(d) or calendar.previous_session(d) in blocked for d in buys["session"])
    reviews = res.trades.filter(pl.col("exit_reason").str.starts_with("monthly review"))
    assert all(is_month_end(calendar.previous_session(d)) for d in reviews["exit"])


def test_momentum_buys_the_strongest_twelve_month_returns():
    f = _frame({"SPY": _flat(), "BIL": _flat(daily=0.0001), **_stocks()})
    res = engine.run(f, START, DAYS[-1], risk=PORTFOLIO, costs=FREE,
                     strategy=mm.MonthlyMomentum(mm.Params(sizing="weight")))
    first_day = res.decisions["session"].min()
    snap = f.filter(pl.col("session") == first_day)
    expected = set(mm.rank(snap).head(5)["symbol"])
    bought = set(res.decisions.filter(pl.col("session") == first_day)["symbol"])
    assert bought == expected
    assert res.equity["positions"].max() <= 5


def test_emergency_stop_sells_between_reviews():
    crash = _walk(0.004, seed=1)
    crash[400:] *= 0.4                                         # 60% overnight drop mid-month
    f = _frame({"SPY": _flat(), "BIL": _flat(daily=0.0001), "CRASH": crash, **_stocks(6)})
    res = engine.run(f, START, DAYS[-1], risk=PORTFOLIO, costs=FREE,
                     strategy=mm.MonthlyMomentum(mm.Params(sizing="weight")))
    stops = res.trades.filter(pl.col("exit_reason").str.starts_with("emergency stop"))
    assert stops.height >= 1 and "CRASH" in stops["symbol"].to_list()


def test_market_filter_moves_to_tbills():
    spy = np.concatenate([_flat(500), _flat(len(DAYS) - 500, daily=-0.003) * _flat(500)[-1] / 100])
    f = _frame({"SPY": spy, "BIL": _flat(daily=0.0001), **_stocks()})
    res = engine.run(f, START, DAYS[-1], risk=PORTFOLIO.__class__(**{**PORTFOLIO.__dict__, "position_limit_exempt": ("BIL",)}),
                     costs=FREE, strategy=mm.MonthlyMomentum(mm.Params(sizing="weight", use_regime=True)))
    buys = res.decisions.filter(pl.col("action") == "buy next open")
    switch = buys.filter(pl.col("symbol") == "BIL")["session"].min()
    assert switch is not None and switch > DAYS[500]                 # only after the market turned down
    assert set(buys.filter(pl.col("session") >= switch)["symbol"]) == {"BIL"}   # no stock buys after


def test_risk_sizing_uses_the_emergency_stop():
    f = _frame({"SPY": _flat(), "BIL": _flat(daily=0.0001), **_stocks()})
    strict = engine.RiskConfig(shutdown_mode="log")
    res = engine.run(f, START, DAYS[-1], risk=strict, costs=FREE, strategy=mm.MonthlyMomentum())
    d = res.decisions.filter(pl.col("action") == "buy next open").row(0, named=True)
    price = f.filter((pl.col("session") == d["session"]) & (pl.col("symbol") == d["symbol"]))["close"][0]
    expected = int(10_000 * 0.0025 // (price * 0.20))           # $25 risk / (20% stop)
    assert f"{expected} shares" in d["reason"]


def test_trend_following_holds_funds_above_average_and_tbills_otherwise():
    up, down = _flat(), _flat(daily=-0.0008)
    f = _frame({"SPY": up, "EFA": down, "IEF": up, "BIL": _flat(daily=0.0001)})
    risk = engine.RiskConfig(shutdown_mode="log", max_positions=6, position_limit_exempt=("SPY", "EFA", "IEF", "BIL"))
    res = engine.run(f, START, DAYS[-1], risk=risk, costs=FREE, strategy=TrendFollowing(("SPY", "EFA", "IEF")))
    first = res.decisions.filter(pl.col("session") == res.decisions["session"].min())
    assert set(first["symbol"]) == {"SPY", "IEF", "BIL"}                # EFA is below its average
    assert res.equity.filter(pl.col("session") > DAYS[330])["exposure"].min() > 0.95   # fully invested
    assert res.trades.height == 0 or "EFA" not in res.trades["symbol"].to_list()


def test_trend_following_ignores_future_bars():
    f = _frame({"SPY": _walk(0.0003, 3, base=100), "EFA": _walk(0.0, 4, base=100),
                "IEF": _walk(0.0001, 5, base=100), "BIL": _flat(daily=0.0001)})
    risk = engine.RiskConfig(shutdown_mode="log", max_positions=6, position_limit_exempt=("SPY", "EFA", "IEF", "BIL"))
    cut = DAYS[600]
    a = engine.run(f, START, DAYS[-1], risk=risk, costs=FREE, strategy=TrendFollowing(("SPY", "EFA", "IEF")))
    b = engine.run(f.filter(pl.col("session") <= cut), START, cut, risk=risk, costs=FREE,
                   strategy=TrendFollowing(("SPY", "EFA", "IEF")))
    assert a.equity.filter(pl.col("session") <= cut).equals(b.equity)
