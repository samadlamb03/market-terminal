"""Tests for our own price adjustment. Hand-made fixtures, not market data."""
from datetime import date

import polars as pl
import pytest

from trading.data.adjust import adjust_symbol
from trading.data.corporate_actions import SCHEMA

D = [date(2024, 1, d) for d in (2, 3, 4, 5, 8)]


def bars(closes, sym="TST"):
    closes = [float(c) for c in closes]
    return pl.DataFrame({"symbol": sym, "session": D[:len(closes)], "open": closes, "high": closes,
                         "low": closes, "close": closes, "volume": [1000.0] * len(closes)})


def events(*rows):
    base = {k: None for k in SCHEMA}
    return pl.DataFrame([base | r for r in rows], schema=SCHEMA)


def test_split_makes_series_continuous():
    # 4:1 split on Jan 4: price goes 400 -> 100 with no real loss.
    out, log = adjust_symbol(bars([400, 400, 100, 101]),
                             events({"symbol": "TST", "ex_date": D[2], "kind": "split", "split_ratio": 4.0}))
    assert out["adj_close"].to_list() == [100, 100, 100, 101]
    assert out["adj_volume"].to_list() == [4000, 4000, 1000, 1000]
    assert log[0]["status"] == "applied"


def test_dividend_counts_as_return():
    # $1 dividend on a $100 stock; price drops to 99 on ex-date. Total return that day = 0.
    out, _ = adjust_symbol(bars([100, 100, 99]),
                           events({"symbol": "TST", "ex_date": D[2], "kind": "cash_dividend", "cash": 1.0}))
    adj = out["adj_close"].to_list()
    assert adj[2] / adj[1] - 1 == pytest.approx(0.0)
    assert out["close"].to_list() == [100, 100, 99]  # raw untouched


def test_spin_off_uses_new_company_price():
    # Parent $50; holders get 0.5 new shares worth $20 each ($10), parent opens at $40.
    spin = {"NEW": pl.DataFrame({"session": [D[2]], "close": [20.0]})}
    out, log = adjust_symbol(bars([50, 50, 40]),
                             events({"symbol": "TST", "ex_date": D[2], "kind": "spin_off",
                                     "spin_symbol": "NEW", "spin_rate": 0.5}), spin)
    adj = out["adj_close"].to_list()
    assert adj[2] / adj[1] - 1 == pytest.approx(0.0)
    assert log[0]["factor"] == pytest.approx(0.8)


def test_implausible_dividend_is_skipped_and_flagged():
    out, log = adjust_symbol(bars([30, 30, 32]),
                             events({"symbol": "TST", "ex_date": D[2], "kind": "cash_dividend", "cash": 60.0}))
    assert (out["adj_close"] > 0).all()                       # never negative
    assert log[0]["status"].startswith("skipped")
    assert out["suspect"].to_list() == [False, True, True]


def test_spin_off_without_price_is_flagged():
    out, log = adjust_symbol(bars([50, 50, 40]),
                             events({"symbol": "TST", "ex_date": D[2], "kind": "spin_off",
                                     "spin_symbol": "MISSING", "spin_rate": 0.5}))
    assert "no price" in log[0]["status"] and out["suspect"][2]


def test_ticker_history_collects_old_dividends_and_ignores_previous_owner():
    from trading.data.corporate_actions import RENAME_SCHEMA, events_for, symbol_segments
    renames = pl.DataFrame([
        {"old_symbol": "HCP", "new_symbol": "PEAK", "date": date(2019, 11, 6)},
        {"old_symbol": "PEAK", "new_symbol": "DOC", "date": date(2024, 3, 4)},
    ], schema=RENAME_SCHEMA)
    assert symbol_segments("DOC", renames) == [
        ("DOC", date(2024, 3, 4), None), ("PEAK", date(2019, 11, 6), date(2024, 3, 4)),
        ("HCP", None, date(2019, 11, 6))]
    acts = events(
        {"symbol": "HCP", "ex_date": date(2018, 5, 1), "kind": "cash_dividend", "cash": 0.37},
        {"symbol": "PEAK", "ex_date": date(2022, 5, 1), "kind": "cash_dividend", "cash": 0.30},
        {"symbol": "DOC", "ex_date": date(2022, 6, 1), "kind": "cash_dividend", "cash": 0.23},  # other company
        {"symbol": "DOC", "ex_date": date(2025, 5, 1), "kind": "cash_dividend", "cash": 0.30},
    )
    got = events_for("DOC", acts, renames)
    assert got["cash"].to_list() == [0.37, 0.30, 0.30]
    assert set(got["symbol"]) == {"DOC"}


def test_events_stack_and_non_session_ex_date_rolls_forward():
    # Dividend dated on a weekend (Jan 6) applies from Monday Jan 8; then factors multiply.
    ev = events({"symbol": "TST", "ex_date": D[1], "kind": "split", "split_ratio": 2.0},
                {"symbol": "TST", "ex_date": date(2024, 1, 6), "kind": "cash_dividend", "cash": 0.5})
    out, _ = adjust_symbol(bars([100, 50, 50, 50, 49.5]), ev)
    f = out["price_factor"].to_list()
    assert f[0] == pytest.approx(0.5 * 0.99) and f[3] == pytest.approx(0.99) and f[4] == 1.0
