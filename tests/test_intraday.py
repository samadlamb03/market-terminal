"""Tests for the day-trading research code, on synthetic bars only (no files, no network)."""
from datetime import date

import polars as pl
import pytest

from trading.backtest.costs import CostModel
from trading.intraday import daily_proxy as dp
from trading.intraday import portfolio as pf
from trading.intraday.scorecard import pdt_breaches, scorecard
from trading.intraday.strategies import Bar, Candidate, momentum_breakout, vwap_reversion, vwap_series


def flat_day(price=100.0, n=78, v=1000.0):
    return [Bar(5 * i, price, price + 0.05, price - 0.05, price, v) for i in range(n)]


def with_bars(bars, changes):
    out = list(bars)
    for i, b in changes.items():
        out[i] = b
    return out


# ---------- helpers ----------

def test_vwap_weights_by_volume():
    bars = [Bar(0, 10, 10, 10, 10, 100), Bar(5, 20, 20, 20, 20, 300)]
    assert vwap_series(bars) == [10, 17.5]


# ---------- Strategy A ----------

def breakout_day():
    bars = flat_day()
    bars = with_bars(bars, {6: Bar(30, 100, 100.6, 100, 100.5, 3000)})       # breakout bar closes 100.5
    bars = with_bars(bars, {i: Bar(5 * i, 100.55, 100.65, 100.5, 100.6, 1000) for i in range(7, 78)})
    return bars


def test_a_enters_next_bar_open_and_is_flat_by_1555():
    c = momentum_breakout("X", breakout_day(), prior=flat_day())
    assert c and c.entry_minute == 35 and c.entry == 100.55
    assert c.exit_minute == 380 and c.exit_reason == "flat by 15:55"
    assert c.stop < c.entry


def test_a_no_entry_in_first_15_minutes():
    bars = flat_day()
    bars = with_bars(bars, {1: Bar(5, 100, 101, 100, 100.9, 3000)})
    bars = with_bars(bars, {i: Bar(5 * i, 100.9, 100.95, 100.85, 100.9, 1000) for i in range(2, 78)})
    c = momentum_breakout("X", bars, prior=flat_day())
    assert c is None or c.entry_minute > 15


def test_a_stop_gap_fills_at_open_and_filters_apply():
    bars = breakout_day()
    bars = with_bars(bars, {10: Bar(50, 98.0, 98.2, 97.5, 98.0, 1000)})      # gaps far below the stop
    c = momentum_breakout("X", bars, prior=flat_day())
    assert c.exit_reason == "stop" and c.exit == 98.0 and c.exit_minute == 50
    assert momentum_breakout("X", breakout_day(), prior=flat_day(), regime_ok=False) is None
    assert momentum_breakout("X", breakout_day(), prior=flat_day(), rel_volume=[1.0] * 78) is None


# ---------- Strategy B ----------

def dip_day():
    bars = flat_day()
    dip = {20: Bar(100, 100, 100, 98.5, 98.6, 1000),            # far below VWAP: arms
           21: Bar(105, 98.6, 99.0, 98.4, 98.9, 1000),          # closes above the previous high (99.0 > 100?) no
           22: Bar(110, 98.9, 99.3, 98.8, 99.2, 1000)}          # closes 99.2 > previous high 99.0: entry signal
    bars = with_bars(bars, dip)
    rest = {i: Bar(5 * i, 99.3, 100.2, 99.2, 100.1, 1000) for i in range(23, 78)}
    return with_bars(bars, rest)


def test_b_enters_after_stabilising_and_exits_at_vwap():
    c = vwap_reversion("X", dip_day(), prior=flat_day())
    assert c and c.strategy == "B" and c.entry_minute == 115 and c.entry == 99.3
    assert c.exit_reason == "target (VWAP)" and c.exit_minute == 115
    assert c.stop < 98.4


def test_b_skips_big_gaps_and_has_a_12_bar_limit():
    assert vwap_reversion("X", dip_day(), prior=flat_day(), prev_close=90.0) is None
    bars = dip_day()
    bars = with_bars(bars, {i: Bar(5 * i, 99.3, 99.4, 99.2, 99.3, 1000) for i in range(23, 78)})
    c = vwap_reversion("X", bars, prior=flat_day())
    assert c.exit_reason == "12 bars maximum" and c.exit_minute == 115 + 55


# ---------- portfolio ----------

def cand(sym, entry_m, exit_m, entry=100.0, stop=99.0, exit_px=101.0):
    return Candidate(sym, "A", entry_m, entry, stop, exit_m, exit_px, "flat by 15:55", "test")


def test_sizing_by_risk_and_position_cap():
    assert pf.size(cand("X", 0, 10), 10_000, 0, 0) == 10          # $25 risk / $1 = 25, capped at 10% = 10 shares
    assert pf.size(cand("X", 0, 10, stop=90.0), 10_000, 0, 0) == 2  # $25 / $10 = 2
    assert pf.size(cand("X", 0, 10, stop=100.0), 10_000, 0, 0) == 0


def test_five_open_positions_and_daily_loss_stop():
    rates = {s: (0.0, 0.0) for s in "ABCDEFG"}
    skipped = {}
    six = [cand(s, 10, 100) for s in "ABCDEF"]
    assert len(pf.run_day(six, 10_000, rates, skipped)) == 5 and skipped == {"5 positions open": 1}
    big_loss = [cand("A", 10, 20, stop=90.0, exit_px=50.0), cand("B", 30, 40)]   # 25 shares lose $1,250
    t = pf.run_day(big_loss, 100_000, rates)
    assert len(t) == 1 and t[0].pnl == -1250                       # 1% of $100,000 lost: B is refused


def test_costs_reduce_pnl():
    t = pf.run_day([cand("A", 10, 20)], 10_000, {"A": (0.001, 0.001)})[0]
    assert t.entry_fill == pytest.approx(100.1) and t.exit_fill == pytest.approx(100.899)


# ---------- scorecard ----------

def test_pdt_rule_counts_rolling_five_days():
    assert pdt_breaches([1, 1, 1, 0, 0]) == 0
    assert pdt_breaches([2, 2, 0, 0, 0, 0]) == 4                   # days 2-5 each see 4 in the window
    assert pdt_breaches([4]) == 1


def test_scorecard_daily_shares_and_months():
    days = [date(2026, 1, d) for d in (5, 6, 7)] + [date(2026, 2, 2)]
    s = scorecard(days, [10, -5, 0, -20], [1, 1, 0, 1], 1000)
    assert s["days_up"] == 0.25 and s["days_down"] == 0.5 and s["days_traded"] == 0.75
    assert s["worst_day"] == -20 and s["months_up"] == 0.5 and s["total_pnl"] == -15


# ---------- context ----------

def test_relative_volume_uses_only_previous_sessions():
    from trading.intraday.context import add_relative_volume
    rows = [{"session": date(2026, 1, d), "minute": m, "v": float(v)}
            for d, v in ((5, 100), (6, 100), (7, 300)) for m in (0, 5)]
    df = add_relative_volume(pl.DataFrame(rows), n=2)
    last = df.filter(pl.col("session") == date(2026, 1, 7))
    assert last["rv"].to_list() == [3.0, 3.0]                      # 300 vs the previous two days' 100
    assert df.filter(pl.col("session") == date(2026, 1, 5))["rv"].null_count() == 2


def test_regime_is_known_before_the_open():
    from trading.intraday.context import regime_by_day
    days = [date(2020, 1, 1) + __import__("datetime").timedelta(days=i) for i in range(202)]
    closes = [100.0] * 200 + [50.0, 50.0]
    r = regime_by_day(pl.DataFrame({"session": days, "close": closes}))
    assert r[days[200]] is False                                    # yesterday equal to its average: not above
    closes = [100.0] * 200 + [150.0, 10.0]
    r = regime_by_day(pl.DataFrame({"session": days, "close": closes}))
    assert r[days[201]] is True                                     # uses yesterday's 150, not today's 10


def test_spy_trending_down_below_vwap_blocks_b():
    from trading.intraday.context import spy_context
    bars = [Bar(5 * i, 100 - 0.1 * i, 100 - 0.1 * i, 100 - 0.1 * i, 100 - 0.1 * i, 1000) for i in range(10)]
    ok, ret = spy_context(bars)
    assert ok[0] and not ok[45] and ret[45] == pytest.approx(-0.009)


# ---------- daily open-to-close proxy ----------

def test_gap_rules_and_cost_math():
    panel = pl.DataFrame({"session": [date(2026, 1, 5)] * 3, "symbol": ["A", "B", "C"],
                          "gap": [-0.02, 0.0, 0.02], "sigma": [0.01] * 3, "adv": [2e9] * 3,
                          "oc": [0.01, 0.01, 0.01]})
    costs = CostModel.load()
    down = dp.trades(panel, "gap down", costs, "funds")
    up = dp.trades(panel, "gap up", costs, "funds")
    every = dp.trades(panel, "every day", costs, "funds")
    assert [t.symbol for t in down] == ["A"] and [t.symbol for t in up] == ["C"] and len(every) == 3
    rate = (3.35 + 1.0) / 1e4
    assert down[0].net == pytest.approx(1.01 * (1 - rate - 0.3e-4) / (1 + rate) - 1)
    pnl, n = dp.daily_pnl(down, [date(2026, 1, 5)], 10_000)
    assert n == [1] and pnl[0] == pytest.approx(10_000 * 0.25 * down[0].net)
