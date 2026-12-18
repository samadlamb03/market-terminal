"""Replay the LIVE bot's own code (trading/bot/core.py) through 2017-2026, day by day.

Why: the earlier backtests ran Strategy T through the research engine. The bot is a separate,
simpler program. This replay feeds history through the bot's actual functions (signals,
targets, plan_orders, apply_fill, check_drawdown) to check that the bot does what was tested,
and to show one long record through the 2020 crash and the 2022 bear market.

No rule is changed or tuned here: this is a check of the code, not a new test of the idea.
The 2024+ holdout was already used once (docs/results/trend_holdout.md); this does not reopen it.

How it trades, as the bot does:
  - After the close on the last session of each month: decide, using adjusted closes.
  - Next morning: fill at the open, paying the measured spread + slippage (configs/costs.yaml).
  - Whole shares; if a gap up leaves too little cash, the buy is cut to what cash allows.
  - Prices are dividend-adjusted, so dividends are included (on Alpaca they arrive as cash).
  - A 12% drop from the peak pauses the bot. Here a pause lasts until the next month-end,
    as if you sent "resume" then. (It never triggers in this period; see the output.)

Run:  python research/experiments/bot_replay.py
"""
from __future__ import annotations

import json
from datetime import date

import numpy as np
import polars as pl

from trading.backtest import engine
from trading.backtest.costs import CostModel
from trading.backtest.panel import load_features
from trading.bot import core
from trading.config import REPO_ROOT, STORAGE
from trading.strategies.base import is_month_end
from trading.strategies.trend_following import GTAA5, TrendFollowing

START = date(2017, 1, 3)
SYMBOLS = list(core.ASSETS) + [core.CASH]
OUT_CSV = REPO_ROOT / "docs" / "results" / "bot_replay_equity.csv"
PERIODS = {"Development 2017-2021": (date(2017, 1, 3), date(2021, 12, 31)),
           "Validation 2022-2023": (date(2022, 1, 1), date(2023, 12, 31)),
           "Final exam 2024-2026": (date(2024, 1, 2), date(2026, 12, 31)),
           "Whole period": (date(2017, 1, 3), date(2026, 12, 31))}


def replay(feats: pl.DataFrame, costs: CostModel) -> tuple[pl.DataFrame, list[dict], list[dict]]:
    f = feats.filter(pl.col("symbol").is_in(SYMBOLS)).sort("session", "symbol")
    days = sorted(d for d in f["session"].unique().to_list() if d >= START)
    by_day = {d: {r["symbol"]: r for r in g.iter_rows(named=True)}
              for (d,), g in f.filter(pl.col("session") >= START).group_by("session")}
    adj = f.select("symbol", "session", pl.col("adj_close").alias("close"))

    state, pending, equity, trades, events = core.State(), [], [], [], []
    paused_until_review = False
    for d in days:
        bar = by_day[d]
        # Morning: yesterday evening's orders fill at today's open (sells first, then buys).
        for o in sorted(pending, key=lambda o: o["side"] != "sell"):
            r = bar.get(o["symbol"])
            if r is None:
                events.append({"session": str(d), "event": f"no bar for {o['symbol']}: order dropped"})
                continue
            px = r["adj_open"]
            if o["side"] == "sell":
                fill = px * (1 - costs.sell_rate(r["med_dollar_volume"]))
                qty = o["qty"]
            else:
                fill = px * (1 + costs.buy_rate(r["med_dollar_volume"]))
                qty = min(o["qty"], int(state.cash // fill))
                if qty < o["qty"]:
                    events.append({"session": str(d), "event": f"buy {o['symbol']} cut {o['qty']}->{qty} (gap up)"})
            core.apply_fill(state, o["symbol"], o["side"], qty, fill)
            trades.append({"session": str(d), "symbol": o["symbol"], "side": o["side"], "qty": qty,
                           "price": round(fill, 4), "reason": o["reason"]})
        pending = []

        # Evening: value the slice, apply the drawdown rules.
        closes = {s: r["adj_close"] for s, r in bar.items()}
        eq = core.equity(state, closes)
        for m in core.check_drawdown(state, eq):
            events.append({"session": str(d), "event": m})
        equity.append({"session": d, "bot": eq})

        if not is_month_end(d):
            continue
        if state.paused:
            if paused_until_review:            # the month after a pause: "resume"
                state.paused, state.pause_reason, paused_until_review = False, None, False
                events.append({"session": str(d), "event": "resumed at month-end review"})
            else:
                paused_until_review = True
                continue
        sig = core.signals(adj.filter(pl.col("session") <= d))
        tgt = core.targets(sig)
        pending = core.plan_orders(state, tgt, closes)
        state.last_targets = tgt
    return pl.DataFrame(equity), trades, events


def stats(values: np.ndarray, cash_ret: np.ndarray) -> dict:
    r = values[1:] / values[:-1] - 1
    years = len(r) / 252
    dd = values / np.maximum.accumulate(values) - 1
    ex = r - cash_ret[1:]
    return {"yearly_return": (values[-1] / values[0]) ** (1 / years) - 1,
            "worst_drop": dd.min(),
            "volatility": r.std() * np.sqrt(252),
            "sharpe": ex.mean() / ex.std() * np.sqrt(252) if ex.std() > 0 else 0.0}


def main() -> None:
    feats = load_features(engine.NEEDED)
    end = feats["session"].max()
    bot, trades, events = replay(feats, CostModel.load())

    # The research engine, same frozen strategy and risk settings as the final exam, whole period.
    risk = engine.RiskConfig(shutdown_mode="log", max_positions=6, drawdown_shutdown=0.12,
                             position_limit_exempt=GTAA5 + ("BIL",))
    research = engine.run(feats, START, end, risk=risk, strategy=TrendFollowing(GTAA5)).equity \
        .select("session", pl.col("equity").alias("research_engine"))

    px = feats.filter(pl.col("symbol").is_in(["SPY", "BIL"])).select("symbol", "session", "adj_close") \
        .pivot(on="symbol", index="session", values="adj_close")
    df = bot.join(research, on="session", how="left").join(px, on="session", how="left").sort("session")
    df = df.with_columns(pl.col("research_engine").fill_null(strategy="forward"))
    spy0 = df["SPY"][0]
    df = df.with_columns((pl.col("SPY") / spy0 * core.RULES.capital).alias("spy_buy_and_hold"))

    out = {"start": str(START), "end": str(end), "trades": len(trades), "events": events, "periods": {}}
    for name, (a, b) in PERIODS.items():
        p = df.filter(pl.col("session").is_between(a, b))
        cash = np.concatenate([[0.0], p["BIL"].to_numpy()[1:] / p["BIL"].to_numpy()[:-1] - 1])
        out["periods"][name] = {k: stats(p[k].to_numpy(), cash) for k in ("bot", "research_engine", "spy_buy_and_hold")}
    gap = (df["bot"] / df["research_engine"] - 1).abs()
    out["bot_vs_engine_max_gap"] = float(gap.max())
    out["bot_vs_engine_final_gap"] = float(df["bot"][-1] / df["research_engine"][-1] - 1)

    df.select("session", pl.col("bot").round(2).alias("trend_bot"),
              pl.col("spy_buy_and_hold").round(2)).write_csv(OUT_CSV)
    folder = STORAGE / "backtests" / "bot_replay"
    folder.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(trades).write_csv(folder / "trades.csv")
    (folder / "report.json").write_text(json.dumps(out, indent=2, default=str))

    print(f"{START} to {end}: {len(trades)} trades. Bot vs research engine: largest gap {out['bot_vs_engine_max_gap']:.2%}, "
          f"final {out['bot_vs_engine_final_gap']:+.2%}")
    for name, per in out["periods"].items():
        print(f"\n{name}")
        for k, s in per.items():
            print(f"  {k:18s} yearly {s['yearly_return']:+6.1%}  worst drop {s['worst_drop']:6.1%}  "
                  f"vol {s['volatility']:5.1%}  sharpe {s['sharpe']:5.2f}")
    print("\nEvents:", *[f"  {e['session']}: {e['event']}" for e in events] or ["  none"], sep="\n")
    yearly = df.group_by(pl.col("session").dt.year().alias("year")).agg(
        pl.col("bot").last(), pl.col("spy_buy_and_hold").last()).sort("year")
    print(yearly)


if __name__ == "__main__":
    main()
