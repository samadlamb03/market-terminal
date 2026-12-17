"""Earnings dates from SEC EDGAR (free).

Plain English:
- Companies announce quarterly results in an 8-K filing with "Item 2.02: Results of Operations
  and Financial Condition". The filing date is the earnings date. If it was filed after the
  4:00 pm close, the market reacts the next trading day, so that day is used.
- EDGAR only records filings that have happened. Upcoming dates are ESTIMATED: most companies
  report in the same week as a year earlier, so the estimate is the matching release from about
  a year ago plus 52 weeks. Because estimates can be a few days off, the skip treats every
  session within 5 sessions of the estimate as a possible earnings day (measured on 108 stocks:
  median error 1 session, 79% within 3, 95% within 5).
- Funds (ETFs) and many foreign companies don't file 8-K Item 2.02. For those the skip can't be
  applied, and each signal says so.
- Point in time: for a decision on day D, only filings made on or before D are used.

SEC asks automated clients to identify themselves with a contact email (SEC_CONTACT_EMAIL in
.env) and to stay under 10 requests a second. Downloads are cached in storage/earnings/.
"""
from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from trading.config import STORAGE, secrets
from trading.data import calendar

CACHE = STORAGE / "earnings"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/{name}"
ET = ZoneInfo("America/New_York")
UNCERTAINTY_SESSIONS = 5   # measured: 95% of estimates within 5 sessions (docs/DATA_SOURCES.md)
_last_call = [0.0]


@dataclass
class EarningsInfo:
    dates: dict[str, list[date]] = field(default_factory=dict)   # sessions to treat as earnings days
    notes: dict[str, str] = field(default_factory=dict)          # plain-English line per symbol
    unknown: set[str] = field(default_factory=set)               # no EDGAR earnings history


# ---------- downloading ----------

def _get(url: str, retries: int = 4) -> dict:
    email = secrets().sec_contact_email.strip()
    if not email:
        raise RuntimeError("SEC_CONTACT_EMAIL is empty in .env. SEC requires a contact email for downloads.")
    headers = {"User-Agent": f"market-terminal research {email}", "Accept-Encoding": "gzip"}
    for attempt in range(retries):
        wait = 0.2 - (time.monotonic() - _last_call[0])        # at most 5 requests a second
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            if attempt == retries - 1 or e.code not in (403, 429, 500, 502, 503):
                raise
            time.sleep(2 ** attempt * 2)
    return {}


def _cached(path, url: str, max_age_days: float) -> dict:
    if path.exists() and (time.time() - path.stat().st_mtime) < max_age_days * 86400:
        return json.loads(path.read_text())
    data = _get(url)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return data


def ticker_to_cik(max_age_days: float = 7) -> dict[str, int]:
    """SEC's current ticker -> CIK map (today's tickers only)."""
    raw = _cached(CACHE / "company_tickers.json", TICKERS_URL, max_age_days)
    return {v["ticker"].upper().replace("-", "."): int(v["cik_str"]) for v in raw.values()}


def filings(cik: int, since: date, max_age_days: float = 1) -> list[dict]:
    """8-K filings back to `since`: form, filingDate, acceptanceDateTime, items."""
    name = f"CIK{cik:010d}.json"
    sub = _cached(CACHE / "submissions" / name, SUBMISSIONS_URL.format(name=name), max_age_days)
    if not sub:
        return []
    blocks = [sub["filings"]["recent"]]
    earliest = min(blocks[0]["filingDate"], default=str(since))
    if date.fromisoformat(earliest) > since:              # busy filers: older filings are in extra pages
        for extra in sub["filings"].get("files", []):
            if date.fromisoformat(extra["filingTo"]) >= since:
                blocks.append(_cached(CACHE / "submissions" / extra["name"],
                                      SUBMISSIONS_URL.format(name=extra["name"]), 30))
    out = []
    for b in blocks:
        for form, fd, acc, items in zip(b["form"], b["filingDate"], b["acceptanceDateTime"], b["items"]):
            if form == "8-K" and date.fromisoformat(fd) >= since:
                out.append({"form": form, "filingDate": fd, "acceptanceDateTime": acc, "items": items})
    return out


# ---------- turning filings into earnings days (no network; tested) ----------

def release_sessions(filings_: list[dict], asof: date) -> list[date]:
    """Trading sessions on which the market first reacted to each earnings release filed by `asof`."""
    out = set()
    for f in filings_:
        if "2.02" not in (f.get("items") or "").split(","):
            continue
        filed = date.fromisoformat(f["filingDate"])
        if filed > asof:
            continue
        accepted = datetime.fromisoformat(f["acceptanceDateTime"].replace("Z", "+00:00")).astimezone(ET)
        day = filed if calendar.is_session(filed) else calendar.next_session(filed)
        if calendar.is_session(filed) and accepted.date() == filed and accepted.hour >= 16:
            day = calendar.next_session(filed)                 # after the close: reaction next session
        out.add(day)
    return sorted(out)


def expected_next(releases: list[date], asof: date) -> date | None:
    """Estimate the next release after `asof`: the release about a year earlier, plus 52 weeks.
    Falls back to the last release plus the typical gap. None without enough history."""
    past = [d for d in releases if d <= asof]
    if not past:
        return None
    last = past[-1]
    for d in past:                                   # same quarter last year
        guess = d + timedelta(weeks=52)
        if guess > asof and guess > last + timedelta(days=45):
            return guess
    if len(past) >= 3:
        gaps = sorted((b - a).days for a, b in zip(past, past[1:]))
        guess = last + timedelta(days=gaps[len(gaps) // 2])
        if guess > asof:
            return guess
    return None


def window(center: date, n: int = UNCERTAINTY_SESSIONS) -> list[date]:
    start = center if calendar.is_session(center) else calendar.next_session(center)
    return calendar.sessions(calendar.add_sessions(start, -n), calendar.add_sessions(start, n))


def info_for(symbol_filings: dict[str, list[dict] | None], asof: date) -> EarningsInfo:
    """symbol -> its 8-K filings (None when SEC has no company for the ticker)."""
    info = EarningsInfo()
    for sym, fl in symbol_filings.items():
        rel = release_sessions(fl or [], asof)
        if fl is None or not [d for d in rel if d > asof - timedelta(days=400)]:
            info.unknown.add(sym)
            info.notes[sym] = (f"No earnings filings found on SEC EDGAR for {sym} (a fund, or a foreign company "
                               "that reports differently): the 3-day earnings skip could NOT be applied.")
            continue
        nxt = expected_next(rel, asof)
        days = list(rel)
        if nxt:
            days += window(nxt)
            info.notes[sym] = (f"Last earnings {rel[-1]:%b %d}; next expected around {nxt:%b %d} "
                               f"(estimated from past SEC filings, give or take a few days).")
        else:
            info.notes[sym] = f"Last earnings {rel[-1]:%b %d}; next date could not be estimated."
        info.dates[sym] = sorted(set(days))
    return info


def lookup(symbols: list[str], asof: date) -> EarningsInfo:
    """Download (or read from cache) and build earnings info for `symbols` as of `asof`."""
    ciks = ticker_to_cik()
    since = asof - timedelta(days=430)
    fresh = 1 if asof >= date.today() - timedelta(days=3) else 365    # past dates: cache is fine
    data = {s: (filings(ciks[s], since, fresh) if s in ciks else None) for s in symbols}
    return info_for(data, asof)
