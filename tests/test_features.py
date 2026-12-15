"""Indicator tests on hand-made prices (fixtures, not market data)."""
import math
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from trading.features import indicators as ind


def _bars(symbol: str, closes, start=date(2020, 1, 1), seed=0) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    closes = np.asarray(closes, dtype=float)
    n = len(closes)
    return pl.DataFrame({
        "symbol": [symbol] * n,
        "session": [start + timedelta(days=i) for i in range(n)],
        "adj_open": closes * (1 + rng.normal(0, 0.003, n)),
        "adj_high": closes * 1.01,
        "adj_low": closes * 0.99,
        "adj_close": closes,
        "adj_volume": rng.integers(1_000, 2_000, n).astype(float),
    })


def _random_walk(n, seed):
    rng = np.random.default_rng(seed)
    return 50 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))


def test_no_indicator_uses_future_bars():
    """Values on day t must not change when everything after t is deleted."""
    df = pl.concat([_bars("AAA", _random_walk(300, 1)), _bars("BBB", _random_walk(300, 2), seed=1)])
    full = ind.add_standard(df)
    for cut in [70, 150, 260, 299]:
        day = df["session"].unique().sort()[cut]
        part = ind.add_standard(df.filter(pl.col("session") <= day))
        a = full.filter(pl.col("session") == day).sort("symbol").select(ind.FEATURES)
        b = part.filter(pl.col("session") == day).sort("symbol").select(ind.FEATURES)
        assert a.equals(b), f"look-ahead at cut {cut}"


def test_symbols_do_not_leak_into_each_other():
    a = _bars("AAA", np.linspace(10, 20, 100))
    b = _bars("BBB", np.linspace(500, 100, 100))
    both = ind.add_standard(pl.concat([a, b])).filter(pl.col("symbol") == "AAA")
    alone = ind.add_standard(a)
    assert both.select(ind.FEATURES).equals(alone.select(ind.FEATURES))


def test_values_on_known_series():
    closes = [100.0 * 1.01 ** i for i in range(80)]           # +1% every day
    out = ind.add_standard(_bars("UP", closes)).sort("session")
    last = out.row(-1, named=True)
    assert last["ret_1d"] == pytest.approx(0.01)
    assert last["ret_20d"] == pytest.approx(1.01 ** 20 - 1)
    assert last["ret_60d_skip5"] == pytest.approx(1.01 ** 60 - 1)
    assert last["sma_20"] == pytest.approx(np.mean(closes[-20:]))
    assert last["vol_20d"] == pytest.approx(0, abs=1e-12)     # constant return, no volatility
    assert last["rsi_14"] == pytest.approx(100)               # only gains
    assert last["high_close_20d"] == pytest.approx(closes[-1])
    assert last["sma_200"] is None                            # not enough history: null, not guessed


def test_atr_counts_gaps():
    df = _bars("GAP", [100.0] * 20 + [120.0] * 20)
    out = ind.add_standard(df).sort("session")
    gap_day = out.row(20, named=True)
    # true range on the gap day = 120*1.01 - 100 = 21.2, not just the 2.4 high-low range
    assert out["atr_14"][20] > out["atr_14"][19]
    assert gap_day["atr_14"] == pytest.approx((13 * 2.0 + 21.2) / 14)


def test_relative_volume_excludes_today():
    df = _bars("V", [10.0] * 30).with_columns(pl.lit(100.0).alias("adj_volume"))
    df = df.with_columns(pl.when(pl.int_range(pl.len()) == 29).then(500.0)
                         .otherwise(pl.col("adj_volume")).alias("adj_volume"))
    out = ind.add_standard(df).sort("session")
    assert out["rel_volume_20d"][29] == pytest.approx(5.0)
    assert not math.isnan(out["rel_volume_20d"][28])
