"""NYSE trading calendar.

Plain English: markets are closed on weekends and holidays and close early on
some days. To tell a *missing* bar from a day the market was simply shut, we
compare our data against the official exchange calendar (exchange_calendars
library, calendar code XNYS). Times are stored in UTC and shown in New York time.
"""
from __future__ import annotations

from datetime import date
from functools import lru_cache

import exchange_calendars as xc
import pandas as pd

ET = "America/New_York"


@lru_cache
def _cal():
    return xc.get_calendar("XNYS")


def sessions(start: date, end: date) -> list[date]:
    """Every trading day between start and end, inclusive."""
    idx = _cal().sessions_in_range(pd.Timestamp(start), pd.Timestamp(end))
    return [d.date() for d in idx]


def is_session(day: date) -> bool:
    return bool(_cal().is_session(pd.Timestamp(day)))


def previous_session(day: date) -> date:
    """The last trading day strictly before `day`."""
    ts = pd.Timestamp(day)
    if is_session(day):
        return _cal().previous_session(ts).date()
    return _cal().date_to_session(ts, direction="previous").date()


def next_session(day: date) -> date:
    """The first trading day strictly after `day`."""
    ts = pd.Timestamp(day)
    if is_session(day):
        return _cal().next_session(ts).date()
    return _cal().date_to_session(ts, direction="next").date()


def add_sessions(day: date, n: int) -> date:
    """The trading day n sessions after `day` (n < 0: before it)."""
    for _ in range(abs(n)):
        day = next_session(day) if n > 0 else previous_session(day)
    return day


def session_close_utc(day: date) -> pd.Timestamp:
    """Closing time (UTC) of a trading day; early closes handled by the calendar."""
    return _cal().session_close(pd.Timestamp(day))


def is_early_close(day: date) -> bool:
    return session_close_utc(day).tz_convert(ET).hour < 16
