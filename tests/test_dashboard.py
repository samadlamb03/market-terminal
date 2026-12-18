"""Dashboard data functions on hand-made fills and prices (fixtures, not market data)."""
from datetime import date, datetime, timezone

import polars as pl
import pytest

from dashboard import data
from trading.bot.core import State
from tests.test_bot import UP, make_bars


def order(cid, sym, side, qty, price, when):
    return {"client_order_id": cid, "symbol": sym, "side": side, "filled_qty": qty,
            "filled_avg_price": price, "filled_at": when}


JAN4 = datetime(2027, 1, 4, 14, 31, tzinfo=timezone.utc)


def test_fills_keep_only_the_bots_filled_orders():
    orders = [order("trend-2026-12-SPY-buy", "SPY", "buy", "10", "700.5", JAN4),
              order("manual-1", "AAPL", "buy", "1", "200", JAN4),                  # not the bot's
              order("trend-2026-12-IEF-buy", "IEF", "buy", "0", "0", None)]        # never filled
    f = data.fills_table(orders)
    assert f["symbol"].to_list() == ["SPY"] and f["amount"][0] == pytest.approx(7005.0)
    assert f["date"][0] == date(2027, 1, 4)


def test_equity_curve_starts_in_cash_then_follows_holdings_and_spy():
    days = [date(2027, 1, d) for d in (4, 5, 6)]
    spy = pl.DataFrame({"session": days, "close": [100.0, 110.0, 99.0]})
    closes = pl.DataFrame({"symbol": ["IEF"] * 3, "session": days, "close": [50.0, 51.0, 49.0]})
    fills = data.fills_table([order("trend-2027-01-IEF-buy", "IEF", "buy", "100", "50",
                                    datetime(2027, 1, 5, 14, 31, tzinfo=timezone.utc))])
    eq = data.equity_curve(fills, closes, spy, start=days[0])
    assert eq["bot"].to_list() == [10_000.0, 10_100.0, 9_900.0]        # cash, then 100 IEF + $5,000 cash
    assert eq["spy"].to_list() == [10_000.0, 11_000.0, 9_900.0]


def test_equity_curve_before_any_trade_is_flat():
    days = [date(2026, 12, 15), date(2026, 12, 16)]
    eq = data.equity_curve(data.fills_table([]), pl.DataFrame(schema={"symbol": pl.Utf8, "session": pl.Date, "close": pl.Float64}),
                           pl.DataFrame({"session": days, "close": [700.0, 707.0]}), start=days[0])
    assert eq["bot"].to_list() == [10_000.0, 10_000.0] and eq["spy"][1] == pytest.approx(10_100.0)


def test_fund_signals_explain_each_decision():
    adj, _ = make_bars(date(2026, 11, 30), {**UP, "EFA": -0.001})(None, None)
    sig = data.fund_signals(adj)
    efa = sig.filter(pl.col("fund") == "EFA").row(0, named=True)
    spy = sig.filter(pl.col("fund") == "SPY").row(0, named=True)
    assert efa["decision"] == "T-bills" and "below its 200-day average" in efa["reason"]
    assert spy["decision"] == "hold" and "above its 200-day average" in spy["reason"]


def test_next_review_is_the_last_session_of_the_month():
    assert data.next_review(date(2026, 12, 17)) == date(2026, 12, 31)
    assert data.next_review(date(2026, 12, 31)) == date(2026, 12, 31)


def test_positions_include_cash_and_weights():
    t = data.positions_table(State(cash=5_000, holdings={"IEF": 50}), {"IEF": 100.0})
    assert t["fund"].to_list() == ["IEF", "cash"] and t["weight"].to_list() == ["50%", "50%"]


def test_recent_messages_newest_first(tmp_path, monkeypatch):
    (tmp_path / "messages.log").write_text(
        "--- 2026-12-16 17:30\nTrend bot (paper)\n\nWed Dec 16: not invested yet.\n"
        "--- 2026-12-17 08:38\nTrend bot (paper): test message.\n", encoding="utf-8")
    monkeypatch.setattr(data, "PAPER_DIR", tmp_path)
    m = data.recent_messages()
    assert m[0][0] == "2026-12-17 08:38" and m[1] == ("2026-12-16 17:30", "Wed Dec 16: not invested yet.")


def test_holdout_curve_file_is_committed_and_readable():
    c = data.holdout_curve()
    assert c.columns == ["session", "trend_strategy", "spy_buy_and_hold"] and c.height > 700


def test_replay_curve_file_is_committed_and_readable():
    c = data.replay_curve()
    assert c.columns == ["session", "trend_bot", "spy_buy_and_hold"] and c.height > 2400
    assert c["trend_bot"][0] == pytest.approx(10_000, rel=0.01)
