"""Strategies A and B from docs/STRATEGIES.md on one symbol's 5-minute bars for one day.

Plain English:
- A bar is 5 minutes of trading. `minute` is when it starts, counted from the 9:30 ET open
  (0 = 9:30-9:35, 330 = 15:00-15:05, 380 = 15:50-15:55).
- Signals use only completed bars. An order fills at the NEXT bar's open, never the bar that
  caused it.
- When a stop and a target could both have been hit inside one bar, the stop is assumed to
  come first (the cautious choice). A stop that gaps fills at the bar's open, which can be
  worse than the stop.
- Positions are flat by 15:55 ET, or at the last bar on early-close days.
- Filters that need other data (relative volume by time of day, sector strength, market
  regime, SPY's trend) are passed in. When they are not given they are NOT applied, and the
  result must say so.

Output: candidate trades with prices before costs. Costs and sizing are applied in portfolio.py.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import pstdev
from typing import Sequence

FLAT_MINUTE = 380          # the 15:50-15:55 bar: positions exit at its close, 15:55 ET
NO_ENTRY_BEFORE = 15       # A: no entries in the first 15 minutes
NO_ENTRY_FROM = 330        # A: no entries after 15:00 ET


@dataclass(frozen=True)
class Bar:
    minute: int
    o: float
    h: float
    l: float
    c: float
    v: float


@dataclass
class Candidate:
    symbol: str
    strategy: str
    entry_minute: int
    entry: float
    stop: float           # initial stop, for sizing
    exit_minute: int
    exit: float
    exit_reason: str
    reason: str


def vwap_series(bars: Sequence[Bar]) -> list[float]:
    """Session VWAP after each bar (typical price weighted by volume)."""
    out, pv, vol = [], 0.0, 0.0
    for b in bars:
        pv += (b.h + b.l + b.c) / 3 * b.v
        vol += b.v
        out.append(pv / vol if vol > 0 else b.c)
    return out


def atr_series(bars: Sequence[Bar], n: int = 14, prior: Sequence[Bar] = ()) -> list[float | None]:
    """Average true range over the last n bars, after each of today's bars. `prior` (the
    previous session's bars) warms it up; without it the first n-1 bars have no ATR."""
    allb = list(prior) + list(bars)
    trs = []
    for i, b in enumerate(allb):
        pc = allb[i - 1].c if i else b.c
        trs.append(max(b.h - b.l, abs(b.h - pc), abs(b.l - pc)))
    out = []
    for i in range(len(prior), len(allb)):
        out.append(sum(trs[i - n + 1:i + 1]) / n if i + 1 >= n else None)
    return out


def _exit_scan(bars, start, stop, target_fn=None, trail_atr=None, atr=None, entry=None,
               max_bars=None):
    """Walk forward from bar index `start` (the entry bar) and return (minute, price, reason)."""
    high_since = entry
    for k in range(start, len(bars)):
        b = bars[k]
        if b.l <= stop:
            return b.minute, min(stop, b.o), "stop"
        if target_fn is not None:
            t = target_fn(k)
            if t is not None and b.h >= t:
                return b.minute, max(t, b.o), "target (VWAP)"
        if trail_atr is not None:
            high_since = max(high_since, b.h)
            if high_since >= entry + atr:                     # ahead by 1 ATR: start trailing
                stop = max(stop, high_since - trail_atr * atr)
        last = k == len(bars) - 1 or bars[k + 1].minute > FLAT_MINUTE
        if b.minute >= FLAT_MINUTE or last:
            return b.minute, b.c, "flat by 15:55"
        if max_bars is not None and k - start + 1 >= max_bars:
            return b.minute, b.c, f"{max_bars} bars maximum"
    b = bars[-1]
    return b.minute, b.c, "flat by 15:55"


def momentum_breakout(symbol: str, bars: Sequence[Bar], prior: Sequence[Bar] = (),
                      rel_volume: Sequence[float] | None = None,
                      beats_sector: Sequence[bool] | None = None,
                      regime_ok: bool = True, lookback: int = 20) -> Candidate | None:
    """Strategy A, the first signal of the day. Entry: a completed bar closes above the highest
    high of the prior 20 completed bars and above session VWAP (plus relative volume > 1.5 and
    beating the sector ETF, when given); no entries before 9:45 or after 15:00. Exit: stop 1.5
    ATR below entry, trailing 1.5 ATR below the high once ahead by 1 ATR; flat by 15:55."""
    if not regime_ok:
        return None
    allb = list(prior) + list(bars)
    vw = vwap_series(bars)
    atr = atr_series(bars, prior=prior)
    off = len(prior)
    for i in range(len(bars) - 1):
        b = bars[i]
        if b.minute < NO_ENTRY_BEFORE or b.minute >= NO_ENTRY_FROM or atr[i] is None:
            continue
        j = off + i
        if j < lookback:
            continue
        hh = max(x.h for x in allb[j - lookback:j])
        if not (b.c > hh and b.c > vw[i]):
            continue
        if rel_volume is not None and not rel_volume[i] > 1.5:
            continue
        if beats_sector is not None and not beats_sector[i]:
            continue
        e = bars[i + 1]
        if e.minute >= FLAT_MINUTE:
            return None
        stop = e.o - 1.5 * atr[i]
        m, px, why = _exit_scan(bars, i + 1, stop, trail_atr=1.5, atr=atr[i], entry=e.o)
        return Candidate(symbol, "A", e.minute, e.o, stop, m, px, why,
                         f"closed {b.c:.2f} above the 20-bar high {hh:.2f} and VWAP {vw[i]:.2f}")
    return None


def vwap_reversion(symbol: str, bars: Sequence[Bar], prior: Sequence[Bar] = (),
                   prev_close: float | None = None, market_ok: Sequence[bool] | None = None,
                   z_entry: float = 2.0, z_window: int = 20, max_bars: int = 12,
                   stabilise: bool = True) -> Candidate | None:
    """Strategy B, the first signal of the day. Entry: the close is more than 2 standard
    deviations below VWAP (z-score of the deviation over the last 20 bars), then a completed bar
    closes above the previous bar's high. Skip a gap over 5% and, when given, bars where SPY is
    trending down below its own VWAP. Exit: touch of VWAP; stop 1 ATR below the signal low;
    12 bars maximum; flat by 15:55."""
    if prev_close and bars and abs(bars[0].o / prev_close - 1) > 0.05:
        return None                                          # news-driven gap
    vw = vwap_series(bars)
    atr = atr_series(bars, prior=prior)
    dev = [b.c - v for b, v in zip(bars, vw)]
    armed_low = None
    for i in range(len(bars) - 1):
        b = bars[i]
        if b.minute >= FLAT_MINUTE - 5 or atr[i] is None:
            continue
        window = dev[max(0, i - z_window + 1):i + 1]
        sd = pstdev(window) if len(window) >= 5 else 0.0
        z = dev[i] / sd if sd > 0 else 0.0
        if armed_low is None:
            if z < -z_entry and (market_ok is None or market_ok[i]):
                armed_low = b.l
                if stabilise:
                    continue
            else:
                continue
        armed_low = min(armed_low, b.l)
        if stabilise and not (i > 0 and b.c > bars[i - 1].h):
            continue
        e = bars[i + 1]
        stop = armed_low - atr[i]
        m, px, why = _exit_scan(bars, i + 1, stop, target_fn=lambda k: vw[k - 1],
                                max_bars=max_bars)
        return Candidate(symbol, "B", e.minute, e.o, stop, m, px, why,
                         f"fell more than {z_entry} standard deviations below VWAP, then closed "
                         f"above the previous bar's high")
    return None
