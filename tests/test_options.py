"""Tests for the options bot's rules (no network)."""
from datetime import date

from trading.options import rules


def trend(n=220, step=0.1, start=50.0):
    return [start + i * step for i in range(n)]


def test_call_setup_on_new_high_in_uptrend():
    closes = trend()
    s = rules.setup_for("XLF", closes, 71.9)
    assert s and s.side == "call" and "20-day high" in s.reason


def test_put_setup_on_new_low_in_downtrend():
    closes = trend(step=-0.1, start=80)
    s = rules.setup_for("XLF", closes, 58.1)
    assert s and s.side == "put"


def test_no_setup_without_breakout_or_history():
    closes = trend()
    closes[-1] = closes[-5]               # not a new high
    assert rules.setup_for("XLF", closes, 1.0) is None
    assert rules.setup_for("XLF", trend(150), 1.0) is None


def test_expiration_30_to_45_days_closest_to_38():
    today = date(2026, 1, 2)
    exps = ["2026-01-23", "2026-02-02", "2026-02-09", "2026-02-13", "2026-02-20"]
    assert rules.pick_expiration(exps, today) == "2026-02-09"     # 38 days
    assert rules.pick_expiration(["2026-01-20", "2026-03-30"], today) is None


def test_strike_nearest_price_and_right_type():
    cs = [{"type": "call", "expiration": "E", "strike": k} for k in (9, 10, 11)] + \
         [{"type": "put", "expiration": "E", "strike": 10.2}]
    assert rules.pick_strike(cs, "call", "E", 10.4)["strike"] == 10
    assert rules.pick_strike(cs, "put", "E", 10.4)["strike"] == 10.2


def test_sizing_one_percent_at_the_stop():
    assert rules.contracts_to_buy(2.00) == 1      # $200 premium, $100 at risk
    assert rules.contracts_to_buy(0.50) == 4      # $50 premium, $25 risk each
    assert rules.contracts_to_buy(2.01) == 0      # over the price cap
    assert rules.contracts_to_buy(1.00, 5_000) == 1


def test_exits():
    d = date(2026, 1, 2)
    assert rules.exit_reason(1.0, 0.5, "2026-02-20", d).startswith("stop")
    assert rules.exit_reason(1.0, 1.5, "2026-02-20", d).startswith("target")
    assert rules.exit_reason(1.0, 1.1, "2026-01-23", d).startswith("time")
    assert rules.exit_reason(1.0, 1.1, "2026-02-20", d) is None


def test_earnings_skip_only_for_stocks():
    nxt = [date(2026, 1, d) for d in (5, 6, 7, 8, 9, 12)]
    assert rules.near_earnings("BAC", {date(2026, 1, 9)}, nxt)
    assert not rules.near_earnings("BAC", {date(2026, 1, 12)}, nxt)   # 6th session: allowed
    assert not rules.near_earnings("XLF", {date(2026, 1, 9)}, nxt)     # funds have no earnings
