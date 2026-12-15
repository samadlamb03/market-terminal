"""Trend bot tests with a fake broker, fake prices and a fake phone (no network)."""
from datetime import date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from trading.bot import core, runner
from trading.bot.core import State
from trading.data import calendar

ET = runner.ET
SYMS = list(core.ASSETS) + [core.CASH]


class FakeBroker:
    def __init__(self, fill=True):
        self.orders, self.fill = {}, fill

    def submit(self, symbol, side, qty, client_id):
        oid = f"o{len(self.orders)}"
        self.orders[oid] = {"symbol": symbol, "side": side, "qty": qty, "client_id": client_id}
        return oid

    def order(self, oid):
        o = self.orders[oid]
        return {"status": "filled" if self.fill else "new", "filled_qty": o["qty"] if self.fill else 0,
                "filled_avg_price": 100.0}

    def positions(self):
        return {}


class FakePhone:
    def __init__(self, cmds=()):
        self.cmds = list(cmds)

    def commands(self, offset):
        c, self.cmds = self.cmds, []
        return c, offset + len(c)


def make_bars(end: date, trend: dict[str, float], n=300):
    """Prices ending on `end`: each symbol drifts by trend[sym] per day and ends at exactly 100."""
    days = calendar.sessions(end - timedelta(days=500), end)[-n:]
    rows = []
    for s in SYMS:
        d = trend.get(s, 0.0001)
        closes = 100 * np.exp(d * (np.arange(n) - (n - 1)))
        rows.append(pl.DataFrame({"symbol": [s] * n, "session": days, "close": closes}))
    df = pl.concat(rows)
    return lambda symbols, start: (df, df)


MONTH_END = date(2026, 11, 30)          # last session of November 2026
AFTER_CLOSE = datetime(2026, 11, 30, 17, 30, tzinfo=ET)
UP = {s: 0.001 for s in core.ASSETS}


def test_month_end_first_run_buys_all_funds_above_average():
    st, msgs, sent = runner.run_once(State(), FakeBroker(), make_bars(MONTH_END, UP), FakePhone(), AFTER_CLOSE)
    assert {o["symbol"] for o in sent} == set(core.ASSETS)
    assert all(o["side"] == "buy" and o["qty"] == 19 for o in sent)     # 10,000 x 20% x 99% / $100
    assert st.last_review == "2026-11" and len(st.pending) == 5
    assert any("Monthly review" in m for m in msgs)


def test_fund_below_average_goes_to_tbills():
    trend = {**UP, "EFA": -0.001}
    st, _, sent = runner.run_once(State(), FakeBroker(), make_bars(MONTH_END, trend), FakePhone(), AFTER_CLOSE)
    assert {o["symbol"] for o in sent} == {"SPY", "IEF", "VNQ", "DBC", "BIL"}
    assert st.last_targets["BIL"] == pytest.approx(0.2)


def test_no_trades_mid_month():
    mid = date(2026, 11, 16)
    st, msgs, sent = runner.run_once(State(), FakeBroker(), make_bars(mid, UP), FakePhone(),
                                     datetime(2026, 11, 16, 17, 30, tzinfo=ET))
    assert sent == [] and st.last_review is None


def test_fills_update_the_ledger_then_next_month_only_trades_changes():
    broker = FakeBroker()
    st, _, _ = runner.run_once(State(), broker, make_bars(MONTH_END, UP), FakePhone(), AFTER_CLOSE)
    nxt = calendar.next_session(MONTH_END)
    st, msgs, sent = runner.run_once(st, broker, make_bars(nxt, UP), FakePhone(),
                                     datetime.combine(nxt, datetime.min.time().replace(hour=17, minute=30), ET))
    assert st.pending == [] and st.holdings == {s: 19 for s in core.ASSETS}
    assert st.cash == pytest.approx(10_000 - 5 * 19 * 100)
    assert any(m.startswith("Filled") for m in msgs) and sent == []
    # December month-end: DBC drops below its average -> sell DBC, buy T-bills; nothing else.
    dec = date(2026, 12, 31)
    st, _, sent = runner.run_once(st, broker, make_bars(dec, {**UP, "DBC": -0.001}), FakePhone(),
                                  datetime(2026, 12, 31, 17, 30, tzinfo=ET))
    assert [(o["side"], o["symbol"]) for o in sent] == [("sell", "DBC"), ("buy", "BIL")]


def test_pause_command_blocks_orders_and_resume_allows_them():
    st, msgs, sent = runner.run_once(State(), FakeBroker(), make_bars(MONTH_END, UP), FakePhone(["pause"]), AFTER_CLOSE)
    assert sent == [] and st.paused and st.last_review is None
    st, _, sent = runner.run_once(st, FakeBroker(), make_bars(MONTH_END, UP), FakePhone(["resume"]), AFTER_CLOSE)
    assert not st.paused and len(sent) == 5


def test_drawdown_alert_at_8_and_pause_at_12():
    st = State(cash=0, holdings={"SPY": 100}, peak=10_000)
    assert core.check_drawdown(st, 9_300) == [] and not st.alerted       # -7%: nothing
    assert "Alert" in core.check_drawdown(st, 9_150)[0] and not st.paused  # -8.5%: alert only
    assert core.check_drawdown(st, 9_000) == []                       # alert sent once
    assert "PAUSED" in core.check_drawdown(st, 8_700)[0] and st.paused
    assert core.check_drawdown(st, 8_600) == []                       # not repeated


def test_resume_after_drawdown_pause_restarts_the_peak():
    st = State(cash=0, holdings={"SPY": 85}, peak=10_000, paused=True, pause_reason="drawdown")
    st, msgs, _ = runner.run_once(st, FakeBroker(), make_bars(date(2026, 11, 16), UP), FakePhone(["resume"]),
                                  datetime(2026, 11, 16, 17, 30, tzinfo=ET))
    assert not st.paused and st.peak == pytest.approx(8_500)


def test_stale_prices_mean_no_decisions():
    old = make_bars(date(2026, 11, 27), UP)                            # missing the month-end bar
    st, msgs, sent = runner.run_once(State(), FakeBroker(), old, FakePhone(), AFTER_CLOSE)
    assert sent == [] and st.last_review is None and "not available" in msgs[0]


def test_before_the_close_uses_yesterday_and_ignores_todays_partial_bar():
    assert runner.expected_session(datetime(2026, 11, 30, 12, 0, tzinfo=ET)) == date(2026, 11, 27)
    assert runner.expected_session(datetime(2026, 11, 29, 17, 30, tzinfo=ET)) == date(2026, 11, 27)  # Sunday


def test_missed_month_end_is_caught_up_within_three_sessions():
    assert core.review_due(date(2026, 12, 2), "2026-10") == ("2026-11", True)
    assert core.review_due(date(2026, 12, 2), "2026-11") == (None, False)
    assert core.review_due(date(2026, 12, 15), "2026-10") == (None, False)
    assert core.review_due(MONTH_END, "2026-10") == ("2026-11", False)


def test_dry_run_sends_nothing():
    broker = FakeBroker()
    st, _, sent = runner.run_once(State(), broker, make_bars(MONTH_END, UP), FakePhone(), AFTER_CLOSE, dry_run=True)
    assert len(sent) == 5 and broker.orders == {}


def test_unfilled_orders_block_the_next_review():
    broker = FakeBroker(fill=False)
    st, _, _ = runner.run_once(State(), broker, make_bars(MONTH_END, UP), FakePhone(), AFTER_CLOSE)
    st.last_review = "2026-10"                                          # pretend a review is due again
    st, msgs, sent = runner.run_once(st, broker, make_bars(MONTH_END, UP), FakePhone(), AFTER_CLOSE)
    assert sent == [] and "still unconfirmed" in msgs[-1]


def test_order_ids_are_unique_per_month_and_side():
    broker = FakeBroker()
    runner.run_once(State(), broker, make_bars(MONTH_END, UP), FakePhone(), AFTER_CLOSE)
    ids = [o["client_id"] for o in broker.orders.values()]
    assert len(ids) == len(set(ids)) and ids[0].startswith("trend-2026-11-")


def test_only_the_paper_endpoint_is_accepted():
    from trading.config import Secrets
    with pytest.raises(ValueError):
        Secrets(alpaca_base_url="https://api.alpaca.markets", _env_file=None)


def test_evening_update_once_per_day_with_the_days_change():
    st = State(cash=0, holdings={"SPY": 100},
               last_equity=9_900, last_update="2026-11-13")
    day = date(2026, 11, 16)
    when = datetime(2026, 11, 16, 17, 30, tzinfo=ET)
    st, msgs, _ = runner.run_once(st, FakeBroker(), make_bars(day, UP), FakePhone(), when)
    assert msgs[0].startswith("Mon Nov 16: slice $10,000. Today +$100 (+1.01%)")
    assert st.last_update == "2026-11-16" and st.last_equity == 10_000
    st, msgs, _ = runner.run_once(st, FakeBroker(), make_bars(day, UP), FakePhone(), when)   # second run, same day
    assert not any("slice $" in m for m in msgs)


def test_evening_update_before_the_first_trade_says_when_it_starts():
    st, msgs, _ = runner.run_once(State(), FakeBroker(), make_bars(date(2026, 12, 14), UP), FakePhone(),
                                  datetime(2026, 12, 14, 17, 30, tzinfo=ET))
    assert "not invested yet" in msgs[0] and "Dec 31" in msgs[0]