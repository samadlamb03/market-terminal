"""Strategy C tests on hand-made prices (fixtures, not market data)."""
from datetime import date

import numpy as np
import polars as pl
import pytest

from trading.data import calendar
from trading.features.indicators import add_standard
from trading.strategies import swing_momentum as sm

DAYS = calendar.sessions(date(2023, 1, 3), date(2024, 6, 28))
DAY = DAYS[-1]


def _bars(symbol, closes):
    closes = np.asarray(closes, float)
    n = len(closes)
    return pl.DataFrame({
        "symbol": [symbol] * n, "session": DAYS[-n:],
        "open": closes, "high": closes * 1.01, "low": closes * 0.99, "close": closes, "volume": [1e6] * n,
        "adj_open": closes, "adj_high": closes * 1.01, "adj_low": closes * 0.99,
        "adj_close": closes, "adj_volume": [1e6] * n,
    })


def _walk(drift, seed, n=len(DAYS)):
    rng = np.random.default_rng(seed)
    return 50 * np.exp(np.cumsum(rng.normal(drift, 0.015, n)))


def _universe(symbols):
    return pl.DataFrame({"symbol": symbols, "eligible": [True] * len(symbols),
                         "med_dollar_volume": [5e7] * len(symbols)})


def _market(spy_drift=0.001, n_stocks=30):
    frames = [_bars("SPY", 400 * (1 + spy_drift) ** np.arange(len(DAYS)))]   # smooth trend, no noise
    # stock i has drift rising with i, so the strongest are the highest numbers
    frames += [_bars(f"S{i:02d}", _walk(-0.002 + 0.0002 * i, i)) for i in range(n_stocks)]
    feats = add_standard(pl.concat(frames))
    return feats, _universe([f"S{i:02d}" for i in range(n_stocks)])


def test_picks_come_from_top_decile_and_are_explained():
    feats, uni = _market()
    signals, summary = sm.generate(feats, uni, DAY, earnings={})
    assert summary["regime_ok"]
    assert summary["top_decile"] == 3                       # 10% of 30
    assert 1 <= len(signals) <= 3
    for s in signals:
        assert s.entry_session == calendar.next_session(DAY)
        assert s.stop_price < s.reference_price
        assert s.expected_return is None and s.probability is None   # no invented confidence
        assert f"${s.reference_price:.2f}" in s.explanation            # text built from recorded values
        assert s.warnings == []


def test_cash_like_funds_are_excluded():
    feats, uni = _market()
    tbill = _bars("TBIL", 50 * 1.0002 ** np.arange(len(DAYS)))   # rises every day, almost no volatility
    feats = pl.concat([feats, add_standard(tbill)], how="diagonal_relaxed")
    uni = pl.concat([uni, _universe(["TBIL"])])
    signals, summary = sm.generate(feats, uni, DAY, earnings={})
    assert "TBIL" not in {s.symbol for s in signals} and summary["removed_low_volatility"] >= 1


def test_no_entries_when_market_below_200_day():
    feats, uni = _market(spy_drift=-0.002)
    signals, summary = sm.generate(feats, uni, DAY, earnings={})
    assert signals == [] and not summary["regime_ok"]


def test_ineligible_symbols_never_signal():
    feats, uni = _market()
    uni = uni.with_columns(pl.lit(False).alias("eligible"))
    assert sm.generate(feats, uni, DAY, earnings={})[0] == []


def test_earnings_skip_and_missing_earnings_warning():
    feats, uni = _market()
    base, _ = sm.generate(feats, uni, DAY, earnings={})
    target = base[0].symbol
    soon = {target: [calendar.add_sessions(DAY, 2)]}
    after, summary = sm.generate(feats, uni, DAY, earnings=soon)
    assert target not in {s.symbol for s in after} and summary["skipped_earnings"] == 1
    unknown, _ = sm.generate(feats, uni, DAY, earnings=None)
    assert all("NOT applied" in w for s in unknown for w in s.warnings)


def test_signals_ignore_future_bars():
    feats, uni = _market()
    mid = DAYS[-40]
    cut = add_standard(feats.filter(pl.col("session") <= mid).select(
        "symbol", "session", "open", "high", "low", "close", "volume",
        "adj_open", "adj_high", "adj_low", "adj_close", "adj_volume"))
    a, _ = sm.generate(feats, uni, mid, earnings={})
    b, _ = sm.generate(cut, uni, mid, earnings={})
    assert [s.model_dump() for s in a] == [s.model_dump() for s in b]


@pytest.mark.parametrize("args,expected", [
    ((105, 95, 110, 2.0, 3), None),               # stop at 110 - 3*2 = 104: still holding
    ((103, 95, 110, 2.0, 3), "trailing stop"),    # below 104
    ((105, 106, 108, 2.0, 3), "trend exit"),      # below the 20-day average
    ((105, 100, 106, 2.0, 20), "time exit"),      # 20 sessions held
])
def test_exit_rules(args, expected):
    assert sm.exit_reason(*args) == expected
