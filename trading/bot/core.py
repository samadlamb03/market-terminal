"""Index trend bot: every decision it makes, with no network calls, so each one can be tested.

Plain English: the bot looks after a pretend $10,000 slice of the Alpaca PAPER account.
On the last trading day of each month, after the close, it checks five index funds:
  SPY (US stocks), EFA (international stocks), IEF (US Treasuries),
  VNQ (real estate), DBC (commodities).
Each fund closing above its 200-day average gets a 20% slice. Each one below gets its slice
moved into BIL (a T-bill fund, close to cash). Orders go in after the close and fill at the
next morning's open. This is Strategy T, tested in docs/results/free_strategy_comparison.md
and docs/results/trend_holdout.md.

Safety rules (docs/RISK_MANAGEMENT.md, "Exceptions for the index trend bot"):
  - 8% below the slice's peak: phone alert.
  - 12% below the peak: automatic pause. No orders until you send "resume".
  - "pause" from you stops all orders until "resume".
  - Paper account only; whole shares only; no leverage, shorts or options.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import date

import polars as pl

from trading.data import calendar
from trading.strategies.base import is_month_end

ASSETS = ("SPY", "EFA", "IEF", "VNQ", "DBC")
CASH = "BIL"
NAMES = {"SPY": "US stocks", "EFA": "international stocks", "IEF": "US Treasuries",
         "VNQ": "real estate", "DBC": "commodities", "BIL": "T-bills"}


@dataclass(frozen=True)
class Rules:
    capital: float = 10_000.0
    assets: tuple[str, ...] = ASSETS
    cash_symbol: str = CASH
    average_days: int = 200
    invest_fraction: float = 0.99      # keep 1% spare for the gap between the close and the next open
    alert_drawdown: float = 0.08
    pause_drawdown: float = 0.12
    catch_up_sessions: int = 3         # if the PC was off on month-end, still review within 3 sessions


RULES = Rules()


@dataclass
class State:
    """Everything the bot remembers between runs (saved to storage/bot/state.json)."""
    cash: float = RULES.capital
    holdings: dict[str, int] = field(default_factory=dict)
    peak: float = RULES.capital
    paused: bool = False
    pause_reason: str | None = None
    alerted: bool = False
    last_review: str | None = None              # "2026-12" = the month-end already reviewed
    last_targets: dict[str, float] = field(default_factory=dict)
    pending: list[dict] = field(default_factory=list)   # orders sent, not yet confirmed filled
    telegram_offset: int = 0
    last_update: str | None = None              # session of the last evening update
    last_equity: float = RULES.capital          # slice value at that update

    @classmethod
    def from_dict(cls, d: dict) -> "State":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    def to_dict(self) -> dict:
        return asdict(self)


def signals(adj: pl.DataFrame, rules: Rules = RULES) -> pl.DataFrame:
    """One row per fund: latest adjusted close, its 200-day average, distance, above or not.

    `adj` has symbol, session, close (dividend- and split-adjusted). Raises if any fund
    lacks 200 days of data, rather than guessing.
    """
    out = (adj.filter(pl.col("symbol").is_in(rules.assets)).sort("symbol", "session")
           .with_columns(pl.col("close").rolling_mean(rules.average_days).over("symbol").alias("average"))
           .group_by("symbol").agg(pl.col("session").last(), pl.col("close").last(), pl.col("average").last())
           .with_columns((pl.col("close") / pl.col("average") - 1).alias("distance"))
           .with_columns((pl.col("distance") > 0).alias("above"))
           .sort("symbol"))
    missing = set(rules.assets) - set(out.filter(pl.col("average").is_not_null())["symbol"])
    if missing:
        raise ValueError(f"Not enough price history for {sorted(missing)}: no decision made.")
    return out


def targets(sig: pl.DataFrame, rules: Rules = RULES) -> dict[str, float]:
    w = 1 / len(rules.assets)
    t = {r["symbol"]: w for r in sig.iter_rows(named=True) if r["above"]}
    off = round(1 - len(t) * w, 6)
    if off > 0:
        t[rules.cash_symbol] = off
    return t


def equity(state: State, prices: dict[str, float]) -> float:
    return state.cash + sum(q * prices[s] for s, q in state.holdings.items() if q)


def plan_orders(state: State, new_targets: dict[str, float], prices: dict[str, float],
                rules: Rules = RULES) -> list[dict]:
    """Orders for the next open. Same rules as the backtest (trading/strategies/trend_following.py):
    sell funds that dropped below their average; resize the T-bill slice when its weight changes;
    buy funds newly above their average. Funds that stay above are not traded."""
    eq = equity(state, prices)
    orders, free = [], state.cash
    for sym, qty in sorted(state.holdings.items()):
        if qty <= 0:
            continue
        if sym not in new_targets:
            why = (f"{sym} ({NAMES.get(sym, sym)}) closed below its 200-day average: move its slice to T-bills"
                   if sym != rules.cash_symbol else "all funds are above their averages: T-bills no longer needed")
        elif sym == rules.cash_symbol and new_targets[sym] != state.last_targets.get(sym):
            why = f"T-bill slice changes to {new_targets[sym]:.0%}: resize"
        else:
            continue
        orders.append({"symbol": sym, "side": "sell", "qty": qty, "price": prices[sym], "reason": why})
        free += qty * prices[sym]
    selling = {o["symbol"] for o in orders}
    for sym in list(rules.assets) + [rules.cash_symbol]:
        w = new_targets.get(sym)
        if not w or (state.holdings.get(sym, 0) > 0 and sym not in selling):
            continue
        qty = math.floor(eq * w * rules.invest_fraction / prices[sym])
        qty = min(qty, math.floor(free * 0.995 / prices[sym]))
        if qty <= 0:
            continue
        why = (f"{sym} ({NAMES[sym]}) is above its 200-day average: hold a {w:.0%} slice"
               if sym != rules.cash_symbol else f"T-bills for the funds below their averages ({w:.0%})")
        orders.append({"symbol": sym, "side": "buy", "qty": qty, "price": prices[sym], "reason": why})
        free -= qty * prices[sym]
    return orders


def review_due(last_session: date, last_review: str | None, rules: Rules = RULES) -> tuple[str | None, bool]:
    """(month key to review, is it a catch-up). Reviews happen after the last session of a month;
    if that run was missed (PC off), within the first few sessions of the next month."""
    key = f"{last_session:%Y-%m}"
    if is_month_end(last_session):
        return (key, False) if key != last_review else (None, False)
    s, n = last_session, 0
    while s.month == last_session.month:
        s, n = calendar.previous_session(s), n + 1
    prev = f"{s:%Y-%m}"
    if prev != last_review and n <= rules.catch_up_sessions:
        return prev, True
    return None, False


def check_drawdown(state: State, eq: float, rules: Rules = RULES) -> list[str]:
    """Update the peak; return alert messages. May set state.paused."""
    msgs = []
    if eq > state.peak:
        state.peak, state.alerted = eq, False
    dd = eq / state.peak - 1
    if dd <= -rules.pause_drawdown and not (state.paused and state.pause_reason == "drawdown"):
        state.paused, state.pause_reason = True, "drawdown"
        msgs.append(f"PAUSED: the bot's ${rules.capital:,.0f} slice is {-dd:.1%} below its peak "
                    f"(${state.peak:,.0f}), past the {rules.pause_drawdown:.0%} limit. No orders until you send 'resume'.")
    elif dd <= -rules.alert_drawdown and not state.alerted:
        state.alerted = True
        msgs.append(f"Alert: the slice is {-dd:.1%} below its peak (${state.peak:,.0f}). "
                    f"It pauses itself at -{rules.pause_drawdown:.0%}. Nothing else changes.")
    return msgs


def apply_fill(state: State, symbol: str, side: str, filled_qty: int, price: float) -> None:
    if filled_qty <= 0:
        return
    sign = 1 if side == "buy" else -1
    state.holdings[symbol] = state.holdings.get(symbol, 0) + sign * filled_qty
    if state.holdings[symbol] == 0:
        del state.holdings[symbol]
    state.cash -= sign * filled_qty * price
