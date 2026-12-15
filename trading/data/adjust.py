"""Build our own total-return adjusted prices from raw prices + corporate actions.

Plain English: an adjusted price answers "what is the old price worth in today's
terms?", so that the % change between any two days equals what a shareholder
actually earned (including dividends and spin-offs).

For each event we compute a factor using the RAW close on the session before
the ex-date (call it P):
  split r-for-1           factor = 1 / r            (4:1 split -> old prices / 4)
  cash dividend D         factor = (P - D) / P      (standard CRSP-style method)
  spin-off (k new shares) factor = (P - k*S) / P    S = spun-off company's first close

Every price before the ex-date is multiplied by that factor; factors from later
events stack up (multiply). Volume is scaled the opposite way for splits only.

Safety checks: an event is NOT applied, and is listed in the event log with the
reason, if its factor would be <= 0 or a "dividend" exceeds 50% of the price
(which in practice means a mislabelled spin-off or a data error). A spin-off
whose new company has no price is also logged. Days next to skipped events are
flagged so backtests can avoid trusting returns across them.
"""
from __future__ import annotations

from bisect import bisect_left
from datetime import date

import polars as pl

MAX_DIVIDEND_FRACTION = 0.5
SPIN_PRICE_WINDOW = 5  # sessions after ex-date to look for the spun-off company's first close


def _event_factor(ev: dict, prev_close: float, spin_close: float | None) -> tuple[float | None, str]:
    kind = ev["kind"]
    if kind == "split":
        r = ev["split_ratio"]
        return (1.0 / r, "applied") if r and r > 0 else (None, "skipped: bad split ratio")
    if kind == "cash_dividend":
        d = ev["cash"]
        if d is None or d <= 0:
            return None, "skipped: non-positive dividend"
        if d >= MAX_DIVIDEND_FRACTION * prev_close:
            return None, f"skipped: dividend {d:.4f} is >= 50% of prior close {prev_close:.4f}"
        return (prev_close - d) / prev_close, "applied"
    if kind == "spin_off":
        if spin_close is None:
            return None, f"skipped: no price found for spun-off {ev['spin_symbol']}"
        value = ev["spin_rate"] * spin_close
        if not 0 < value < prev_close:
            return None, f"skipped: spin-off value {value:.4f} not below prior close {prev_close:.4f}"
        return (prev_close - value) / prev_close, "applied"
    return None, f"skipped: unknown kind {kind}"


def adjust_symbol(raw: pl.DataFrame, events: pl.DataFrame,
                  spin_closes: dict[str, pl.DataFrame] | None = None) -> tuple[pl.DataFrame, list[dict]]:
    """Return (raw bars + adj_open/high/low/close/volume + suspect flag, event log)."""
    raw = raw.sort("session")
    sessions: list[date] = raw["session"].to_list()
    closes: list[float] = raw["close"].to_list()
    n = len(sessions)
    price_factor = [1.0] * n
    volume_factor = [1.0] * n
    suspect = [False] * n
    log: list[dict] = []
    spin_closes = spin_closes or {}

    for ev in events.sort("ex_date").iter_rows(named=True):
        i = bisect_left(sessions, ev["ex_date"])  # first session on/after ex-date
        entry = {"symbol": raw["symbol"][0] if n else None, "ex_date": ev["ex_date"], "kind": ev["kind"]}
        if i == 0 or i >= n:
            log.append(entry | {"factor": None, "status": "outside data range"})
            continue
        prev_close = closes[i - 1]
        spin_close = None
        if ev["kind"] == "spin_off":
            sp = spin_closes.get(ev["spin_symbol"])
            if sp is not None and sp.height:
                after = sp.filter(pl.col("session") >= ev["ex_date"]).sort("session").head(SPIN_PRICE_WINDOW)
                spin_close = after["close"][0] if after.height else None
        f, status = _event_factor(ev, prev_close, spin_close)
        log.append(entry | {"factor": f, "status": status})
        if f is None:
            suspect[i - 1] = suspect[i] = True  # return across this day cannot be trusted
            continue
        for j in range(i):  # every day before the ex-date
            price_factor[j] *= f
            if ev["kind"] == "split":
                volume_factor[j] *= ev["split_ratio"]

    out = raw.with_columns(
        pl.Series("price_factor", price_factor), pl.Series("volume_factor", volume_factor),
        pl.Series("suspect", suspect),
    ).with_columns(
        *[(pl.col(c) * pl.col("price_factor")).alias(f"adj_{c}") for c in ("open", "high", "low", "close")],
        (pl.col("volume") * pl.col("volume_factor")).alias("adj_volume"),
    )
    return out, log
