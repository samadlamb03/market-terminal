"""The options bot's rules, as plain functions with no network access (tested in
tests/test_options.py). The backtest and the live bot both call these, so they trade the same way.

Plain English:
- Universe: liquid ETFs and stocks whose near-the-money options cost at most $2.00 a share
  ($200 a contract). That price cap is what lets the 1%-at-risk rule work on a $10,000 slice.
- Setup (checked after each close):
    CALL: the stock is in an uptrend (close above its 50-day average, which is above its 200-day
          average) and closes at a new 20-day high.
    PUT:  the mirror image: downtrend and a new 20-day low.
- Contract: expiring 30-45 days out (closest to 38), strike nearest today's price, and actually
  traded (enough volume today and on most recent days).
- Size: risk = what is lost if the -50% stop is hit = half the premium. At most 1% of the slice
  ($100) per trade, so at most $200 of premium. Whole contracts only; if one contract is too
  expensive, no trade. A gap past -50% can lose more than planned; the backtest counts that.
- Exits (checked after each close, sent for the next session): option down 50% or more, up 50% or
  more, or 21 days or fewer to expiry.
- At most 3 open positions, and one per underlying. No new trade on a stock with earnings
  expected in the next 5 trading days (funds have no earnings).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

SLICE = 10_000.0
RISK_PCT = 0.01
STOP = -0.50
TARGET = 0.50
EXIT_DTE = 21
MIN_DTE, MAX_DTE, IDEAL_DTE = 30, 45, 38
MAX_POSITIONS = 3
MAX_PREMIUM = 2.00                    # per share; one contract = 100 shares
MIN_VOLUME = 50                       # contracts traded on the signal day
MIN_ACTIVE_DAYS = 3                   # of the last 5 sessions with at least one trade
EARNINGS_SESSIONS = 5
FEE_PER_CONTRACT = 0.05               # regulatory pass-through fees per contract per side (Alpaca: $0 commission)
BREAKOUT_DAYS = 20

FUNDS = ["XLF", "EEM", "FXI", "EWZ", "SLV", "GDX", "KRE", "XLU", "TLT", "XLE", "HYG"]
STOCKS = ["F", "BAC", "T", "PFE", "INTC", "VZ", "CSCO", "WFC", "C", "KO", "SOFI", "AAL", "CCL",
          "KMI", "SNAP", "RIVN", "MARA", "PLTR"]
UNIVERSE = FUNDS + STOCKS


@dataclass
class Setup:
    symbol: str
    side: str            # "call" or "put"
    close: float         # unadjusted close, used to pick the strike
    reason: str


def setup_for(symbol: str, closes: list[float], raw_close: float) -> Setup | None:
    """`closes`: adjusted closes, oldest first, ending with today's. Needs 200 days."""
    if len(closes) < 200:
        return None
    c = closes[-1]
    sma50 = sum(closes[-50:]) / 50
    sma200 = sum(closes[-200:]) / 200
    prior = closes[-BREAKOUT_DAYS:-1]
    if c > sma50 > sma200 and c > max(prior):
        return Setup(symbol, "call", raw_close,
                     f"{symbol} closed at a new 20-day high (${raw_close:.2f}) in an uptrend "
                     f"(above its 50-day average ${sma50:.2f}, which is above its 200-day ${sma200:.2f}).")
    if c < sma50 < sma200 and c < min(prior):
        return Setup(symbol, "put", raw_close,
                     f"{symbol} closed at a new 20-day low (${raw_close:.2f}) in a downtrend "
                     f"(below its 50-day average ${sma50:.2f}, which is below its 200-day ${sma200:.2f}).")
    return None


def pick_expiration(expirations: list[str], today: date) -> str | None:
    """The expiry 30-45 calendar days out that is closest to 38 days."""
    ok = [e for e in set(expirations) if MIN_DTE <= (date.fromisoformat(e) - today).days <= MAX_DTE]
    return min(ok, key=lambda e: (abs((date.fromisoformat(e) - today).days - IDEAL_DTE), e)) if ok else None


def pick_strike(contracts: list[dict], side: str, expiration: str, price: float) -> dict | None:
    """The contract of the right type and expiry whose strike is nearest the stock price."""
    pool = [c for c in contracts if c["type"] == side and c["expiration"] == expiration]
    return min(pool, key=lambda c: (abs(c["strike"] - price), c["strike"])) if pool else None


def liquid(volume_today: float, active_days_last5: int) -> bool:
    return volume_today >= MIN_VOLUME and active_days_last5 >= MIN_ACTIVE_DAYS


def contracts_to_buy(ask: float, slice_value: float = SLICE) -> int:
    """Whole contracts so that hitting the -50% stop loses at most 1% of the slice."""
    if ask <= 0 or ask > MAX_PREMIUM:
        return 0
    risk_per_contract = ask * 100 * -STOP
    return int((slice_value * RISK_PCT) // risk_per_contract)


def exit_reason(entry_price: float, mark: float, expiration: str, today: date) -> str | None:
    """Why to sell at the next session, or None to keep holding."""
    change = mark / entry_price - 1
    if change <= STOP:
        return f"stop: the option is down {-change:.0%} (limit 50%)"
    if change >= TARGET:
        return f"target: the option is up {change:.0%} (target 50%)"
    dte = (date.fromisoformat(expiration) - today).days
    if dte <= EXIT_DTE:
        return f"time: {dte} days to expiry (exit at 21 to avoid fast time decay)"
    return None


def near_earnings(symbol: str, earnings_days: set[date], next_sessions: list[date]) -> bool:
    """True if an expected earnings session falls within the next 5 sessions (stocks only)."""
    return symbol not in FUNDS and any(d in earnings_days for d in next_sessions[:EARNINGS_SESSIONS])
