"""Backtest of the options bot on Alpaca's free daily option bars (February 2024 onward).

How a day works, the same way the live bot will:
1. Orders decided last night fill today. Buys pay today's average traded price (VWAP) plus half
   the bid/ask spread; sells receive VWAP minus half the spread. Fees: $0.05 per contract per side.
   If the contract did not trade today, a buy is cancelled and a sell waits for the next day.
2. After the close: each open option is marked at its closing trade price. A -50%, +50% or
   21-days-to-expiry exit is queued for tomorrow. Then new setups are checked and up to
   3 positions in total are queued.

Limits of this test (stated in the results too):
- No free history of bid/ask quotes, so spreads are assumed from today's measurements
  (configs/options_costs.yaml) and also tested at several fixed levels.
- Daily bars only: an option can fall well past -50% before the next day's exit.
- Earnings dates come from SEC filings; past releases are known exactly, so the backtest skips
  earnings a little more accurately than the live bot, whose upcoming dates are estimates.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

import polars as pl
import yaml

from trading.config import REPO_ROOT
from trading.data import calendar, earnings
from trading.options import data, rules


def spread_model(flat: float | None = None):
    """Half-spread as a share of the price: flat, or from configs/options_costs.yaml by price."""
    if flat is not None:
        return lambda mid: flat
    table = yaml.safe_load((REPO_ROOT / "configs" / "options_costs.yaml").read_text())["half_spread_by_mid"]

    def hs(mid: float) -> float:
        for row in table:
            if row["max_mid"] is None or mid < row["max_mid"]:
                return row["half_spread"]
        return table[-1]["half_spread"]
    return hs


@dataclass
class Position:
    symbol: str          # option contract
    underlying: str
    side: str
    expiration: str
    qty: int
    entry_day: date
    entry_price: float   # per share, after spread
    cost: float          # dollars paid including fees
    reason: str
    mark: float = 0.0
    exit_reason: str | None = None


@dataclass
class Result:
    equity: list[tuple[date, float]] = field(default_factory=list)
    trades: list[dict] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=lambda: defaultdict(int))


def load_underlyings(start: date, end: date) -> tuple[dict, dict]:
    """symbol -> {session: adjusted close} and {session: raw close}."""
    from trading.data.alpaca_source import fetch_daily
    syms = rules.UNIVERSE + ["SPY"]
    adj = fetch_daily(syms, start, end, "all")
    raw = fetch_daily(syms, start, end, "raw")
    to = lambda df: {s: dict(zip(g["session"].to_list(), g["close"].to_list()))
                     for (s,), g in df.sort("session").group_by("symbol")}
    return to(adj), to(raw)


def load_earnings(asof_start: date) -> dict[str, list[dict]]:
    ciks = earnings.ticker_to_cik()
    return {s: earnings.filings(ciks[s], asof_start - timedelta(days=430), 365) if s in ciks else None
            for s in rules.STOCKS}


def run(start: date, end: date, adj: dict, raw: dict, filings: dict, contracts: dict,
        half_spread, slice_value: float = rules.SLICE) -> Result:
    res = Result()
    cash = slice_value
    held: list[Position] = []
    to_buy: list[tuple[Position, float]] = []        # (position, close price on signal day)
    days = calendar.sessions(start, end)
    bar_cache: dict[str, dict[date, dict]] = {}
    exp_by_sym = {s: sorted({c["expiration"] for c in cs}) for s, cs in contracts.items()}
    import bisect
    series = {s: (sorted(v), [v[k] for k in sorted(v)]) for s, v in adj.items()}

    def get_bars(syms: list[str]) -> None:
        need = [s for s in syms if s not in bar_cache]
        if not need:
            return
        exps = [date(2000 + int(s[-15:-13]), int(s[-13:-11]), int(s[-11:-9])) for s in need]
        got = data.bars(need, min(exps) - timedelta(days=120), min(max(exps), date.today()))
        for s in need:
            bar_cache[s] = {date.fromisoformat(b["session"]): b for b in got.get(s, [])}

    def fill_price(bar: dict, buying: bool) -> float:
        mid = bar["vw"]
        h = half_spread(mid)
        return mid * (1 + h) if buying else max(mid * (1 - h), 0.0)

    for i, d in enumerate(days):
        # 1a. exits queued last night
        for p in list(held):
            bar = bar_cache[p.symbol].get(d)
            if d >= date.fromisoformat(p.expiration):        # never reached in practice (exit at 21 days)
                u = raw[p.underlying].get(d, 0)
                strike = int(p.symbol[-8:]) / 1000
                px = max(u - strike, 0) if p.side == "call" else max(strike - u, 0)
                p.exit_reason = p.exit_reason or "expired"
            elif p.exit_reason and bar:
                px = fill_price(bar, buying=False)
            else:
                continue
            proceeds = px * 100 * p.qty - rules.FEE_PER_CONTRACT * p.qty
            cash += proceeds
            held.remove(p)
            res.trades.append({"underlying": p.underlying, "contract": p.symbol, "side": p.side,
                               "qty": p.qty, "entry_day": p.entry_day, "exit_day": d,
                               "entry_price": round(p.entry_price, 4), "exit_price": round(px, 4),
                               "cost": round(p.cost, 2), "proceeds": round(proceeds, 2),
                               "pnl": round(proceeds - p.cost, 2), "return": proceeds / p.cost - 1,
                               "exit_reason": p.exit_reason, "entry_reason": p.reason})
        # 1b. buys queued last night
        for p, _ in to_buy:
            bar = bar_cache[p.symbol].get(d)
            if not bar:
                res.skipped["no trade on fill day"] += 1
                continue
            px = fill_price(bar, buying=True)
            qty = rules.contracts_to_buy(px, equity_value(cash, held))
            if qty == 0:
                res.skipped["too expensive at the fill"] += 1
                continue
            cost = px * 100 * qty + rules.FEE_PER_CONTRACT * qty
            if cost > cash:
                res.skipped["not enough cash"] += 1
                continue
            cash -= cost
            p.qty, p.entry_price, p.cost, p.entry_day, p.mark = qty, px, cost, d, bar["c"]
            held.append(p)
        to_buy = []

        # 2. after the close: marks and exits
        for p in held:
            bar = bar_cache[p.symbol].get(d)
            if bar:
                p.mark = bar["c"]
            if not p.exit_reason:
                p.exit_reason = rules.exit_reason(p.entry_price, p.mark, p.expiration, d)
        res.equity.append((d, equity_value(cash, held)))

        # 3. new setups
        slots = rules.MAX_POSITIONS - len(held)
        if slots <= 0 or i == len(days) - 1:
            continue
        busy = {p.underlying for p in held}
        upcoming = calendar.sessions(calendar.next_session(d), calendar.add_sessions(d, rules.EARNINGS_SESSIONS))
        cands = []
        for sym in rules.UNIVERSE:
            if sym in busy or d not in adj.get(sym, {}):
                continue
            keys, vals = series[sym]
            hist = vals[max(0, bisect.bisect_right(keys, d) - 250):bisect.bisect_right(keys, d)]
            st = rules.setup_for(sym, hist, raw[sym][d])
            if not st:
                continue
            if sym in rules.STOCKS:
                if filings.get(sym) is None:
                    res.skipped["no earnings data"] += 1
                    continue
                info = earnings.info_for({sym: filings[sym]}, d)
                if sym in info.unknown or rules.near_earnings(sym, set(info.dates.get(sym, [])), upcoming):
                    res.skipped["earnings within 5 sessions"] += 1
                    continue
            exp = rules.pick_expiration(exp_by_sym.get(sym, []), d)
            c = rules.pick_strike(contracts.get(sym, []), st.side, exp, st.close) if exp else None
            if not c:
                res.skipped["no 30-45 day contract"] += 1
                continue
            cands.append((st, c))
        get_bars([c["symbol"] for _, c in cands])
        ranked = []
        for st, c in cands:
            b = bar_cache[c["symbol"]]
            today = b.get(d)
            last5 = calendar.sessions(calendar.add_sessions(d, -4), d)
            if not today or not rules.liquid(today["v"], sum(1 for x in last5 if x in b)):
                res.skipped["not liquid"] += 1
                continue
            if today["c"] * (1 + half_spread(today["c"])) > rules.MAX_PREMIUM:
                res.skipped["premium over $2.00"] += 1
                continue
            ranked.append((today["v"], st, c))
        for _, st, c in sorted(ranked, key=lambda r: -r[0])[:slots]:
            to_buy.append((Position(c["symbol"], st.symbol, st.side, c["expiration"], 0, d, 0, 0, st.reason),
                           bar_cache[c["symbol"]][d]["c"]))
    return res


def equity_value(cash: float, held: list[Position]) -> float:
    return cash + sum(p.mark * 100 * p.qty for p in held)


def summary(res: Result, spy: dict, start: date, end: date, slice_value: float = rules.SLICE) -> dict:
    """Results for trades entered and days between `start` and `end`. Returns are measured from
    the slice's value on the session before `start` (or $10,000 at the very start), against SPY
    (dividends included) over the same days."""
    eq = [(d, v) for d, v in res.equity if start <= d <= end]
    trades = [t for t in res.trades if start <= t["entry_day"] <= end]
    if not eq:
        return {}
    before = [(d, v) for d, v in res.equity if d < start]
    base_day, base = before[-1] if before else (eq[0][0], slice_value)
    spy_base = spy[max(k for k in spy if k <= base_day)]
    spy_end = spy[max(k for k in spy if k <= eq[-1][0])]
    peak, worst = base, 0.0
    for _, v in eq:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    years = (eq[-1][0] - base_day).days / 365.25
    ret = eq[-1][1] / base - 1
    spy_ret = spy_end / spy_base - 1
    return {"start": base_day, "end": eq[-1][0], "trades": len(trades),
            "calls": sum(t["side"] == "call" for t in trades), "puts": sum(t["side"] == "put" for t in trades),
            "win_rate": len(wins) / len(trades) if trades else float("nan"),
            "avg_win": sum(t["pnl"] for t in wins) / len(wins) if wins else 0.0,
            "avg_loss": sum(t["pnl"] for t in losses) / len(losses) if losses else 0.0,
            "total_pnl": sum(t["pnl"] for t in trades), "end_value": eq[-1][1],
            "return": ret, "cagr": (1 + ret) ** (1 / years) - 1 if years > 0 else float("nan"),
            "spy_return": spy_ret, "spy_cagr": (1 + spy_ret) ** (1 / years) - 1 if years > 0 else float("nan"),
            "max_drawdown": worst,
            "worst_trade": min((t["return"] for t in trades), default=0.0),
            "worst_trade_pnl": min((t["pnl"] for t in trades), default=0.0),
            "exits": {k: sum(1 for t in trades if t["exit_reason"].split(":")[0] == k)
                      for k in ("stop", "target", "time", "expired")}}
