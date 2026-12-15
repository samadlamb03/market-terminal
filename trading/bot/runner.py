"""One daily check of the trend bot, run after the close by Windows Task Scheduler.

Each run: confirm last month's orders filled -> read your phone commands -> get prices ->
check the loss limits -> on month-end, decide and send orders for the next open -> message you.
Most days nothing happens and no message is sent, except a short Friday status.
"""
from __future__ import annotations

import copy
import json
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import polars as pl

from trading.bot import core
from trading.bot.core import NAMES, RULES, Rules, State
from trading.config import STORAGE
from trading.data import calendar

DIR = STORAGE / "bot"
STATE = DIR / "state.json"
JOURNAL = DIR / "journal.jsonl"
ET = ZoneInfo("America/New_York")
FINAL = {"filled", "canceled", "expired", "rejected", "done_for_day", "replaced"}


def load_state() -> State:
    return State.from_dict(json.loads(STATE.read_text())) if STATE.exists() else State()


def save_state(state: State) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state.to_dict(), indent=2))
    os.replace(tmp, STATE)


def expected_session(now: datetime) -> date:
    """The latest session whose closing prices should be available by `now` (ET)."""
    today = now.date()
    if calendar.is_session(today) and now.time() >= datetime.strptime("16:30", "%H:%M").time():
        return today
    return calendar.previous_session(today)


def summary(state: State, prices: dict[str, float], rules: Rules = RULES) -> str:
    eq = core.equity(state, prices)
    lines = [f"Slice value ${eq:,.0f} ({eq / rules.capital - 1:+.1%} since start), "
             f"peak ${state.peak:,.0f} ({eq / state.peak - 1:+.1%})."]
    for s, q in sorted(state.holdings.items()):
        lines.append(f"  {s} ({NAMES.get(s, s)}): {q} shares, ${q * prices[s]:,.0f} ({q * prices[s] / eq:.0%})")
    lines.append(f"  cash: ${state.cash:,.0f}")
    if state.paused:
        lines.append(f"PAUSED ({state.pause_reason}). Send 'resume' to restart.")
    return "\n".join(lines)


def run_once(state: State, broker, bars, notifier, now: datetime, dry_run: bool = False,
             force_review: bool = False, rules: Rules = RULES) -> tuple[State, list[str], list[dict]]:
    """Returns (new state, message lines, orders sent). With dry_run nothing is sent or saved."""
    state = copy.deepcopy(state)
    msgs: list[str] = []
    sent: list[dict] = []

    # 1. Confirm earlier orders.
    still = []
    for p in state.pending:
        o = broker.order(p["id"])
        if o["status"] not in FINAL:
            still.append(p)
            continue
        qty = int(o["filled_qty"])
        core.apply_fill(state, p["symbol"], p["side"], qty, o["filled_avg_price"])
        if qty == p["qty"]:
            msgs.append(f"Filled: {p['side']} {qty} {p['symbol']} at ${o['filled_avg_price']:,.2f}")
        else:
            msgs.append(f"WARNING: {p['side']} {p['symbol']} filled {qty} of {p['qty']} shares "
                        f"(order {o['status']}). Check the Alpaca paper account.")
    state.pending = still

    # 2. Prices.
    symbols = list(rules.assets) + [rules.cash_symbol]
    want = expected_session(now)
    adj, raw = bars(symbols, want - timedelta(days=420))
    adj, raw = adj.filter(pl.col("session") <= want), raw.filter(pl.col("session") <= want)
    last = raw.filter(pl.col("symbol") == "SPY")["session"].max()
    latest = raw.filter(pl.col("session") == last)
    prices = dict(zip(latest["symbol"], latest["close"]))
    stale = last != want or set(prices) != set(symbols)
    if stale:
        msgs.append(f"WARNING: prices for {want} are not available yet (latest {last}, "
                    f"{len(prices)} of {len(symbols)} funds). No decisions today.")
    eq = core.equity(state, prices) if not stale else None

    # 3. Your commands.
    cmds, state.telegram_offset = notifier.commands(state.telegram_offset)
    for c in cmds:
        if c == "pause":
            state.paused, state.pause_reason = True, "you sent pause"
            msgs.append("Paused. No orders until you send 'resume'.")
        elif c == "resume":
            if state.pause_reason == "drawdown" and eq is not None:
                state.peak, state.alerted = eq, False      # start counting losses again from here
            state.paused, state.pause_reason = False, None
            msgs.append("Resumed. The next monthly review will trade as normal.")
        elif c == "status" and eq is not None:
            msgs.append(summary(state, prices, rules))
    if stale:
        return state, msgs, sent

    # 4. Loss limits.
    msgs += core.check_drawdown(state, eq, rules)

    # 5. Monthly review.
    key, catch_up = core.review_due(last, state.last_review, rules)
    if force_review and key is None:
        key = f"{last:%Y-%m}"
    if key:
        sig = core.signals(adj, rules)
        tg = core.targets(sig, rules)
        lines = [f"Monthly review for {key}" + (" (catch-up: the month-end run was missed)" if catch_up else "")
                 + f", closing prices of {last}:"]
        for r in sig.iter_rows(named=True):
            lines.append(f"  {r['symbol']} ({NAMES[r['symbol']]}): {r['distance']:+.1%} vs its 200-day average"
                         f" -> {'hold' if r['above'] else 'T-bills'}")
        if state.pending:
            lines.append("Not trading: earlier orders are still unconfirmed. Will retry tomorrow.")
        elif state.paused:
            lines.append(f"Not trading: the bot is paused ({state.pause_reason}).")
        else:
            orders = core.plan_orders(state, tg, prices, rules)
            for o in sorted(orders, key=lambda o: o["side"] != "sell"):    # sells first
                cid = f"trend-{key}-{o['symbol']}-{o['side']}"
                oid = "dry-run" if dry_run else broker.submit(o["symbol"], o["side"], o["qty"], cid)
                state.pending.append({"id": oid, "client_id": cid, "symbol": o["symbol"],
                                      "side": o["side"], "qty": o["qty"]})
                sent.append(o)
                lines.append(f"  {o['side'].upper()} {o['qty']} {o['symbol']} (~${o['qty'] * o['price']:,.0f}): {o['reason']}")
            if not orders:
                lines.append("No changes: every fund stays where it is.")
            else:
                lines.append("Orders fill at the next market open." + (" (DRY RUN: nothing sent)" if dry_run else ""))
            state.last_targets, state.last_review = tg, key
        msgs.append("\n".join(lines))

    # 6. Check the bot's records against the broker (positions held outside the bot are ignored).
    if not state.pending and not dry_run:
        held = broker.positions()
        for s, q in state.holdings.items():
            if held.get(s, 0) < q:
                msgs.append(f"WARNING: the bot thinks it holds {q} {s}, the paper account shows {held.get(s, 0):g}. "
                            "Was something sold by hand?")

    # 7. Evening update: today's change in value (once per trading day).
    if state.last_update != str(last):
        msgs.insert(0, evening_update(state, prices, last, rules))
        state.last_update, state.last_equity = str(last), core.equity(state, prices)
    return state, msgs, sent


def evening_update(state: State, prices: dict[str, float], day: date, rules: Rules = RULES) -> str:
    eq = core.equity(state, prices)
    if not state.holdings and not state.pending:
        nxt = day
        while not core.is_month_end(nxt):
            nxt = calendar.next_session(nxt)
        return (f"{day:%a %b %d}: not invested yet. The ${eq:,.0f} slice is in cash until the first "
                f"monthly review after the close on {nxt:%b %d}.")
    change = eq - state.last_equity
    total = eq - rules.capital
    held = ", ".join(f"{s} {q}" for s, q in sorted(state.holdings.items())) or "orders pending"
    return (f"{day:%a %b %d}: slice ${eq:,.0f}. Today {'+' if change >= 0 else '-'}${abs(change):,.0f} "
            f"({change / state.last_equity:+.2%}). Since start {'+' if total >= 0 else '-'}${abs(total):,.0f} "
            f"({total / rules.capital:+.1%}). Holding: {held}.")


def main(dry_run: bool = False, force_review: bool = False) -> None:
    from trading.bot.broker import AlpacaPaper, alpaca_bars
    from trading.bot.notify import Telegram

    notifier = Telegram()
    state = load_state()
    now = datetime.now(ET)
    try:
        new, msgs, sent = run_once(state, AlpacaPaper(), alpaca_bars, notifier, now, dry_run, force_review)
    except Exception as exc:                     # tell you, then fail loudly for the task log
        notifier.send(f"Trend bot ERROR on {now:%Y-%m-%d}: {exc.__class__.__name__}: {exc}. No orders were sent after the error.")
        raise
    text = "\n\n".join(msgs)
    if dry_run:
        print(text or "(nothing to report)")
        return
    save_state(new)
    with JOURNAL.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": now.isoformat(), "messages": msgs, "orders": sent,
                            "cash": new.cash, "holdings": new.holdings}, default=str) + "\n")
    if text:
        notifier.send("Trend bot (paper)\n\n" + text)
    print(text or "(nothing to report)")
