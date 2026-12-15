"""Event-driven daily backtest (docs/BACKTESTING.md).

Plain English, one trading day at a time:
  1. Morning: carry out yesterday evening's decisions at today's OPEN price, plus costs.
     Sells first, then buys. A stock that has stopped trading is sold at its last price.
  2. Evening: value everything at today's CLOSE. Check the loss limits.
  3. Evening: decide exits (strategy rules) and entries (strategy ranking, sized by the
     risk rules). Nothing decided tonight can happen before tomorrow's open.

Prices: share counts and fills use the real traded price; day-to-day gains use our adjusted
series, so dividends count. Each decision tonight uses only bars up to tonight.

Risk rules here are the ones the backtest needs to be realistic (docs/RISK_MANAGEMENT.md):
0.25% planned risk per trade, 10% max position, 5 positions, no leverage, 1% of average
volume, daily 1% / weekly 3% loss stops, 8% drawdown shutdown. The sector, correlation and
earnings checks belong to the Phase 5 risk engine and are NOT applied here.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import polars as pl

from trading.backtest.costs import CostModel
from trading.strategies import swing_momentum as sm

NEEDED = ["symbol", "session", "open", "close", "volume", "adj_open", "adj_close", "sma_20", "sma_50",
          "sma_200", "atr_14", "vol_20d", "ret_20d", "ret_60d_skip5", "vol_60d_skip5",
          "avg_volume_20d", "med_dollar_volume", "eligible", "ret_12m_skip1m"]


@dataclass(frozen=True)
class RiskConfig:
    capital: float = 10_000.0
    risk_per_trade: float = 0.0025
    max_position_frac: float = 0.10
    max_positions: int = 5
    max_volume_frac: float = 0.01
    daily_loss_stop: float = 0.01
    weekly_loss_stop: float = 0.03
    drawdown_shutdown: float = 0.08
    shutdown_mode: str = "halt"      # "halt": no new entries ever again (as specified); "log": record and continue
    cash_buffer: float = 0.005       # keep 0.5% cash for opening gaps
    # Broad index / T-bill funds allowed above the single-position limit (needs the user's OK
    # before paper trading; the limit was written for single stocks).
    position_limit_exempt: tuple[str, ...] = ()


@dataclass
class Position:
    symbol: str
    shares: int
    entry_session: date
    entry_price: float               # raw fill price before costs
    entry_adj: float                 # adjusted open on the entry day
    cost_paid: float
    med_dv: float | None
    highest_adj_close: float
    held: int = 0
    last_adj: float = 0.0

    def value(self, adj_price: float) -> float:
        return self.shares * self.entry_price * adj_price / self.entry_adj


@dataclass
class Result:
    equity: pl.DataFrame
    trades: pl.DataFrame
    decisions: pl.DataFrame
    events: list[str] = field(default_factory=list)


def run(features: pl.DataFrame, start: date, end: date, params: sm.Params = sm.P,
        risk: RiskConfig = RiskConfig(), costs: CostModel | None = None, strategy=None) -> Result:
    """`strategy`: anything with exits()/entries() (trading/strategies/base.py).
    Defaults to Strategy C v0.1 with `params`."""
    costs = costs or CostModel.load()
    strategy = strategy or sm.SwingStrategy(params)
    f = features.filter(pl.col("session") <= end).sort("session", "symbol")
    last_bar = dict(f.group_by("symbol").agg(pl.col("session").max()).iter_rows())
    sessions = f.filter(pl.col("session") >= start)["session"].unique().sort().to_list()
    sess_col = f["session"]

    cash = risk.capital
    positions: dict[str, Position] = {}
    pending_exit: dict[str, str] = {}
    pending_entry: list[dict] = []
    peak, prev_equity, week_start_equity, week = cash, cash, cash, None
    halted = in_breach = week_blocked = False
    equity_rows, trades, decisions, events = [], [], [], []

    for day in sessions:
        lo, hi = sess_col.search_sorted(day, "left"), sess_col.search_sorted(day, "right")
        snap = f.slice(lo, hi - lo)
        bars = {r["symbol"]: r for r in snap.filter(pl.col("symbol").is_in(
            list(positions) + [e["symbol"] for e in pending_entry])).iter_rows(named=True)}

        # 1. Morning: exits, then entries, at the open.
        for sym in list(pending_exit):
            b = bars.get(sym)
            if b is None:
                continue                                   # no bar today (halt): try again tomorrow
            p = positions.pop(sym)
            gross = p.value(b["adj_open"])
            cost = gross * costs.sell_rate(p.med_dv)
            cash += gross - cost
            trades.append(_trade(p, day, b["open"], gross, cost, pending_exit.pop(sym)))
        for e in pending_entry:
            b = bars.get(e["symbol"])
            if b is None or b["open"] is None or b["open"] <= 0:
                decisions.append({**_d(day, e["symbol"]), "action": "entry cancelled", "reason": "no bar at the open"})
                continue
            rate = costs.buy_rate(e["med_dv"])
            shares = min(e["shares"], math.floor((cash * (1 - risk.cash_buffer)) / (b["open"] * (1 + rate))))
            if shares <= 0:
                decisions.append({**_d(day, e["symbol"]), "action": "entry cancelled", "reason": "not enough cash at the open"})
                continue
            cost = shares * b["open"] * rate
            cash -= shares * b["open"] + cost
            positions[e["symbol"]] = Position(e["symbol"], shares, day, b["open"], b["adj_open"], cost,
                                              e["med_dv"], b["adj_close"], 0, b["adj_open"])
        pending_entry = []

        # Close any position whose symbol has no bars after today (delisted): sell at its last price.
        for sym, p in list(positions.items()):
            if last_bar[sym] < day and sym not in bars:
                gross = p.value(p.last_adj)
                cost = gross * costs.sell_rate(p.med_dv)
                cash += gross - cost
                trades.append(_trade(p, day, None, gross, cost, "delisted (sold at last price)"))
                positions.pop(sym)
                pending_exit.pop(sym, None)

        # 2. Evening: mark to market.
        for sym, p in positions.items():
            b = bars.get(sym)
            if b is not None:
                p.last_adj = b["adj_close"]
                p.held += 1
                p.highest_adj_close = max(p.highest_adj_close, b["adj_close"])
        equity = cash + sum(p.value(p.last_adj) for p in positions.values())
        iso = day.isocalendar()[:2]
        if iso != week:
            week, week_start_equity, week_blocked = iso, prev_equity, False
        peak = max(peak, equity)
        day_ret, week_ret, dd = equity / prev_equity - 1, equity / week_start_equity - 1, equity / peak - 1
        if dd <= -risk.drawdown_shutdown:
            if not in_breach:
                events.append(f"{day}: drawdown {dd:.1%} reached the {risk.drawdown_shutdown:.0%} limit"
                              + (" - trading halted" if risk.shutdown_mode == "halt" else " (logged, trading continues)"))
            in_breach = True
            halted = halted or risk.shutdown_mode == "halt"
        else:
            in_breach = False
        week_blocked = week_blocked or week_ret <= -risk.weekly_loss_stop
        block = ("drawdown shutdown" if halted else "daily loss stop" if day_ret <= -risk.daily_loss_stop
                 else "weekly loss stop" if week_blocked else None)

        # 3. Evening: exits.
        held_bars = {s: b for s, b in bars.items() if s in positions and s not in pending_exit}
        for sym, why in strategy.exits(day, held_bars, {s: positions[s] for s in held_bars}, snap).items():
            pending_exit[sym] = why

        # 3. Evening: entries. Cash from tomorrow's sells counts, valued at tonight's close.
        open_slots = risk.max_positions - (len(positions) - len(pending_exit))
        wanted = strategy.entries(day, snap, positions, pending_exit, can_enter=block is None)
        if wanted and open_slots > 0:
            freed = sum(positions[s].value(positions[s].last_adj) * (1 - costs.sell_rate(positions[s].med_dv))
                        for s in pending_exit)
            reserved = 0.0
            for e in wanted:
                if open_slots <= 0:
                    break
                if e.symbol in positions and e.symbol not in pending_exit:
                    continue
                price, rate = e.close, costs.buy_rate(e.med_dv)
                if e.weight is not None:
                    shares = math.floor(equity * e.weight / (price * (1 + rate)))
                else:
                    per_share_risk = price * e.stop_pct + price * (rate + costs.sell_rate(e.med_dv))
                    shares = math.floor(equity * risk.risk_per_trade / per_share_risk) if per_share_risk > 0 else 0
                limit_frac = 1.0 if e.symbol in risk.position_limit_exempt else risk.max_position_frac
                caps = {"position limit": math.floor(equity * limit_frac / price),
                        "1% of average volume": math.floor(risk.max_volume_frac * (e.avg_volume_20d or 0)),
                        "cash": math.floor((cash + freed - reserved) * (1 - risk.cash_buffer) / (price * (1 + rate)))}
                limit = min(caps, key=caps.get)
                capped = min(shares, caps[limit])
                if capped <= 0:
                    decisions.append({**_d(day, e.symbol), "action": "rejected",
                                      "reason": "zero shares after " + (limit if shares > 0 else "sizing")})
                    continue
                reserved += capped * price * (1 + rate)
                pending_entry.append({"symbol": e.symbol, "shares": capped, "med_dv": e.med_dv})
                decisions.append({**_d(day, e.symbol), "action": "buy next open",
                                  "reason": f"{e.reason}, {capped} shares"
                                            + (f" (capped by {limit})" if capped < shares else "")})
                open_slots -= 1

        equity_rows.append({"session": day, "equity": equity, "cash": cash, "positions": len(positions),
                            "exposure": 1 - cash / equity if equity else 0.0, "blocked": block})
        prev_equity = equity

    return Result(pl.DataFrame(equity_rows, infer_schema_length=None), pl.DataFrame(trades, infer_schema_length=None),
                  pl.DataFrame(decisions, infer_schema_length=None), events)


def _d(day, sym):
    return {"session": day, "symbol": sym}


def _trade(p: Position, day: date, exit_price, gross: float, cost: float, reason: str) -> dict:
    invested = p.shares * p.entry_price + p.cost_paid
    pnl = gross - cost - invested
    return {"symbol": p.symbol, "entry": p.entry_session, "exit": day, "shares": p.shares,
            "entry_price": p.entry_price, "exit_price": exit_price, "held_sessions": p.held,
            "costs": p.cost_paid + cost, "pnl": pnl, "return": pnl / invested, "exit_reason": reason}
