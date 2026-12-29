"""Download 5-minute bars for the day-trading research (data only, never orders).

Symbols: SPY, QQQ, IWM, DIA, plus every stock that was in the daily top 20 by dollar volume
(trading/intraday/daily_proxy.top_stocks). Each stock is downloaded only for the span of days it
was in that list, plus a month before for warm-up. Run:
    python scripts/download_5min.py
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from trading.intraday import data
from trading.intraday.daily_proxy import FUNDS, top_stocks

START, END = date(2017, 1, 3), date(2026, 12, 8)


def main() -> None:
    allowed = top_stocks(START, END)
    spans: dict[str, list[date]] = {}
    for d, syms in allowed.items():
        for s in syms:
            spans.setdefault(s, [d, d])
            spans[s][0], spans[s][1] = min(spans[s][0], d), max(spans[s][1], d)
    jobs = [(s, START - timedelta(days=40), END) for s in FUNDS] + \
           [(s, a - timedelta(days=40), b) for s, (a, b) in sorted(spans.items())]
    for i, (s, a, b) in enumerate(jobs, 1):
        try:
            n = data.download(s, a, b)
            print(f"[{i}/{len(jobs)}] {s}: {n:,} bars added", flush=True)
        except Exception as exc:
            print(f"[{i}/{len(jobs)}] {s}: FAILED {exc.__class__.__name__}: {exc}", flush=True)


if __name__ == "__main__":
    main()
