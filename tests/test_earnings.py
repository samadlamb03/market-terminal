"""Earnings dates from SEC filings: hand-made filing records (fixtures, not SEC data)."""
from datetime import date

import pytest

from trading.data import earnings as ea
from trading.strategies import swing_momentum as sm
from tests.test_swing_momentum import DAY, _market


def f(filed, accepted, items="2.02,9.01"):
    return {"form": "8-K", "filingDate": filed, "acceptanceDateTime": accepted, "items": items}


# A company reporting four times a year, after the close (4:05 pm ET = 21:05 UTC in winter).
QUARTERLY = [f("2025-01-28", "2025-01-28T21:05:00.000Z"), f("2025-04-29", "2025-04-29T20:05:00.000Z"),
             f("2025-07-29", "2025-07-29T20:05:00.000Z"), f("2025-10-28", "2025-10-28T20:05:00.000Z"),
             f("2026-01-27", "2026-01-27T21:05:00.000Z"),
             f("2025-03-03", "2025-03-03T13:00:00.000Z", items="5.02")]   # not earnings


def test_only_item_202_counts_and_after_close_moves_to_next_session():
    rel = ea.release_sessions(QUARTERLY, asof=date(2026, 2, 1))
    assert date(2025, 3, 3) not in rel and date(2025, 3, 4) not in rel
    assert rel[0] == date(2025, 1, 29)            # filed 4:05 pm Jan 28 -> market reacts Jan 29


def test_before_the_open_counts_the_same_day():
    rel = ea.release_sessions([f("2025-05-01", "2025-05-01T11:30:00.000Z")], asof=date(2025, 6, 1))
    assert rel == [date(2025, 5, 1)]              # 7:30 am ET


def test_no_future_filings_are_used():
    rel = ea.release_sessions(QUARTERLY, asof=date(2025, 6, 1))
    assert max(rel) <= date(2025, 6, 1) and len(rel) == 2


def test_next_date_estimated_from_the_same_quarter_last_year():
    rel = ea.release_sessions(QUARTERLY, asof=date(2026, 3, 15))
    nxt = ea.expected_next(rel, date(2026, 3, 15))
    assert nxt == date(2026, 4, 29)               # Apr 30 2025 + 52 weeks
    assert ea.expected_next([], date(2026, 3, 15)) is None


def test_info_marks_the_estimate_window_and_unknown_symbols():
    info = ea.info_for({"ACME": QUARTERLY, "ETFX": None}, asof=date(2026, 3, 15))
    assert "ETFX" in info.unknown and "could NOT be applied" in info.notes["ETFX"]
    days = info.dates["ACME"]
    assert date(2026, 4, 24) in days and date(2026, 5, 4) in days     # +-3 sessions around Apr 29
    assert "next expected around Apr 29" in info.notes["ACME"]


def test_a_company_with_no_recent_releases_is_unknown():
    old = [f("2023-02-01", "2023-02-01T21:00:00.000Z")]
    assert "OLD" in ea.info_for({"OLD": old}, asof=date(2026, 3, 15)).unknown


def test_signals_use_the_lookup_and_drop_the_global_warning():
    feats, uni = _market()
    base, _ = sm.generate(feats, uni, DAY, earnings={})
    target, other = base[0].symbol, base[1].symbol
    soon = ea.EarningsInfo(dates={target: [__import__("trading.data.calendar", fromlist=["x"]).add_sessions(DAY, 2)],
                                  other: []},
                           notes={target: "x", other: "Last earnings Jan 02; next expected around Mar 01."})
    lookup = lambda symbols, day: soon
    sigs, summary = sm.generate(feats, uni, DAY, earnings=lookup)
    syms = {s.symbol for s in sigs}
    assert target not in syms and summary["skipped_earnings"] == 1
    assert not any("NOT applied" in w for s in sigs for w in s.warnings)
    assert "next expected around Mar 01" in next(s for s in sigs if s.symbol == other).explanation


def test_missing_contact_email_stops_downloads(monkeypatch):
    class S:
        sec_contact_email = ""
    monkeypatch.setattr(ea, "secrets", lambda: S())
    with pytest.raises(RuntimeError, match="SEC_CONTACT_EMAIL"):
        ea._get(ea.TICKERS_URL)
