"""Data for the dashboard. Pure functions (tested in tests/test_dashboard.py) plus thin
read-only loaders. Nothing here places orders: the only broker calls list existing orders."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import polars as pl

from trading.bot import core
from trading.bot.core import NAMES, RULES
from trading.config import BOT_DIR, REPO_ROOT
from trading.data import calendar

ET = ZoneInfo("America/New_York")
PAPER_DIR = REPO_ROOT / "paper_trading"
HOLDOUT_CSV = REPO_ROOT / "docs" / "results" / "trend_holdout_equity.csv"


# ---------- pure functions ----------

def fills_table(orders: list[dict]) -> pl.DataFrame:
    """The bot's filled orders (client id starting "trend-"), oldest first."""
    rows = [{"date": o["filled_at"].astimezone(ET).date(), "symbol": o["symbol"], "side": o["side"],
             "shares": int(o["filled_qty"]), "price": float(o["filled_avg_price"]),
             "fund": NAMES.get(o["symbol"], o["symbol"])}
            for o in orders
            if (o.get("client_order_id") or "").startswith("trend-") and o.get("filled_at") and float(o["filled_qty"] or 0) > 0]
    schema = {"date": pl.Date, "symbol": pl.Utf8, "side": pl.Utf8, "shares": pl.Int64, "price": pl.Float64, "fund": pl.Utf8}
    df = pl.DataFrame(rows, schema=schema) if rows else pl.DataFrame(schema=schema)
    return df.sort("date").with_columns((pl.col("shares") * pl.col("price")).round(2).alias("amount"))


def equity_curve(fills: pl.DataFrame, closes: pl.DataFrame, spy: pl.DataFrame, start: date,
                 capital: float = RULES.capital) -> pl.DataFrame:
    """Daily value of the bot's slice vs the same money in SPY from `start`.

    closes: symbol, session, close (raw prices, as the bot values itself).
    spy: session, close (dividend-adjusted, so the benchmark includes dividends)."""
    days = sorted(d for d in spy["session"].to_list() if d >= start)
    if not days:
        return pl.DataFrame(schema={"session": pl.Date, "bot": pl.Float64, "spy": pl.Float64})
    px = {(r["symbol"], r["session"]): r["close"] for r in closes.iter_rows(named=True)}
    spy0 = spy.filter(pl.col("session") == days[0])["close"][0]
    spy_px = dict(zip(spy["session"], spy["close"]))
    cash, held, out, last = capital, {}, [], {}
    fl = fills.sort("date").iter_rows(named=True)
    pending = next(fl, None)
    for d in days:
        while pending and pending["date"] <= d:
            sign = 1 if pending["side"] == "buy" else -1
            held[pending["symbol"]] = held.get(pending["symbol"], 0) + sign * pending["shares"]
            cash -= sign * pending["shares"] * pending["price"]
            pending = next(fl, None)
        for s in held:
            last[s] = px.get((s, d), last.get(s))
        value = cash + sum(q * last[s] for s, q in held.items() if q and last.get(s) is not None)
        out.append({"session": d, "bot": round(value, 2), "spy": round(capital * spy_px[d] / spy0, 2)})
    return pl.DataFrame(out)


def fund_signals(adj: pl.DataFrame) -> pl.DataFrame:
    """Each fund vs its 200-day average, with the plain-English reason for the decision."""
    sig = core.signals(adj)
    rows = []
    for r in sig.iter_rows(named=True):
        name = NAMES[r["symbol"]]
        cap = name[0].upper() + name[1:]          # keeps "US" in capitals
        if r["above"]:
            why = (f"{cap} closed {r['distance']:.1%} above its 200-day average: the trend is up, "
                   f"so the bot holds a 20% slice.")
        else:
            why = (f"{cap} closed {-r['distance']:.1%} below its 200-day average: the trend is down, "
                   f"so its 20% slice goes to T-bills (BIL).")
        rows.append({"fund": r["symbol"], "holds": name, "close vs 200-day avg": f"{r['distance']:+.1%}",
                     "decision": "hold" if r["above"] else "T-bills", "reason": why})
    return pl.DataFrame(rows)


def next_review(today: date) -> date:
    d = today if calendar.is_session(today) else calendar.next_session(today)
    while not core.is_month_end(d):
        d = calendar.next_session(d)
    return d


def positions_table(state: core.State, prices: dict[str, float]) -> pl.DataFrame:
    eq = core.equity(state, prices)
    rows = [{"fund": s, "holds": NAMES.get(s, s), "shares": q, "price": prices[s],
             "value": round(q * prices[s], 2), "weight": f"{q * prices[s] / eq:.0%}"}
            for s, q in sorted(state.holdings.items())]
    rows.append({"fund": "cash", "holds": "uninvested cash", "shares": None, "price": None,
                 "value": round(state.cash, 2), "weight": f"{state.cash / eq:.0%}"})
    return pl.DataFrame(rows)


# ---------- loaders (read-only) ----------

def load_state() -> core.State:
    p = PAPER_DIR / "state.json"
    if not p.exists():
        p = BOT_DIR / "state.json"
    return core.State.from_dict(json.loads(p.read_text())) if p.exists() else core.State()


def bot_start() -> date:
    p = PAPER_DIR / "journal.jsonl"
    first = p.read_text().splitlines()[0] if p.exists() and p.read_text().strip() else None
    return datetime.fromisoformat(json.loads(first)["at"]).date() if first else date.today()


def alpaca_orders(start: date) -> list[dict]:
    from alpaca.trading.client import TradingClient
    from alpaca.trading.enums import QueryOrderStatus
    from alpaca.trading.requests import GetOrdersRequest
    from trading.config import secrets
    s = secrets()
    s.require_alpaca()
    c = TradingClient(s.alpaca_api_key, s.alpaca_secret_key, paper=True)
    got = c.get_orders(GetOrdersRequest(status=QueryOrderStatus.ALL, limit=500,
                                        after=datetime.combine(start, datetime.min.time(), ET)))
    return [{"client_order_id": o.client_order_id, "symbol": o.symbol, "side": o.side.value,
             "filled_qty": o.filled_qty or 0, "filled_avg_price": o.filled_avg_price or 0,
             "filled_at": o.filled_at} for o in got]


def prices(start: date) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(adjusted, raw) daily closes for the funds, BIL and SPY, from Alpaca."""
    from trading.bot.broker import alpaca_bars
    return alpaca_bars(list(core.ASSETS) + [core.CASH], start)


def holdout_curve() -> pl.DataFrame:
    return pl.read_csv(HOLDOUT_CSV, try_parse_dates=True)


def replay_curve() -> pl.DataFrame:
    """The bot's own code replayed 2017-2026 (research/experiments/bot_replay.py)."""
    return pl.read_csv(REPO_ROOT / "docs" / "results" / "bot_replay_equity.csv", try_parse_dates=True)


def recent_messages(n: int = 3) -> list[tuple[str, str]]:
    """The bot's last n messages as (time, text), newest first."""
    p = PAPER_DIR / "messages.log"
    if not p.exists():
        return []
    chunks = [c.strip() for c in p.read_text(encoding="utf-8").split("--- ") if c.strip()]
    out = []
    for c in chunks[-n:][::-1]:
        stamp, _, text = c.partition("\n")
        out.append((stamp.strip(), text.replace("Trend bot (paper)\n", "").strip()))
    return out
