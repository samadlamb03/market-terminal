"""Strategy C: swing momentum on daily bars (docs/STRATEGIES.md).

Plain English: every evening, rank the tradeable stocks by how steadily they have risen
over the last ~3 months (return divided by volatility, ignoring the last week, which
tends to reverse). Propose buying the strongest 10% if each is still above its 50-day
average, but only when the overall market (SPY) is above its 200-day average.
Sell when price closes below the 20-day average, falls 3 ATR below its highest close
since entry, or after 20 trading days.

All parameters are starting hypotheses (v0.1), to be tested in Phase 4, not tuned.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import polars as pl

from trading.data import calendar
from trading.strategies.signal import Signal

NAME = "C_swing_momentum"
VERSION = "0.1"


@dataclass(frozen=True)
class Params:
    lookback: int = 60
    skip: int = 5
    top_fraction: float = 0.10
    trend_sma: int = 50
    regime_symbol: str = "SPY"
    regime_sma: int = 200
    exit_sma: int = 20
    atr_stop: float = 3.0
    max_hold: int = 20
    earnings_buffer: int = 3
    # Treasury-bill and cash funds (SGOV, BIL) barely move, so return/volatility makes them
    # look like the "steadiest" momentum. Real momentum candidates move at least this much
    # per day on average (0.75% daily is roughly 12% a year).
    min_daily_vol: float = 0.0075
    # Columns for the momentum score; the 20-day variant uses ret_20d / vol_20d (no skip).
    score_return: str = "ret_60d_skip5"
    score_vol: str = "vol_60d_skip5"
    # Switches for the variants listed in docs/STRATEGIES.md ("Tests").
    use_regime: bool = True
    use_trend_exit: bool = True
    use_trailing_stop: bool = True


P = Params()


def score(df: pl.DataFrame, p: Params = P) -> pl.Series:
    """Risk-adjusted momentum: return over the lookback divided by its volatility scaled to it."""
    return df[p.score_return] / (df[p.score_vol] * math.sqrt(p.lookback))


def candidates(today: pl.DataFrame, p: Params = P) -> tuple[pl.DataFrame, dict]:
    """The ranking core, shared by live signals and the backtest.
    `today`: one session's eligible rows with indicators. Returns picks sorted by rank, with
    score, rank and stop_pct columns, plus counts of what each rule removed."""
    summary = {}
    today = today.with_columns(score(today, p).alias("score")).filter(pl.col("score").is_finite())
    summary["eligible_with_score"] = today.height
    n = today.height
    today = today.filter(pl.col(p.score_vol) >= p.min_daily_vol)
    summary["removed_low_volatility"] = n - today.height
    if today.is_empty():
        summary.update(top_decile=0, above_50d=0)
        return today.with_columns(pl.lit(None, pl.Float64).alias("rank"), pl.lit(None, pl.Float64).alias("stop_pct")), summary
    cutoff = today["score"].quantile(1 - p.top_fraction, "higher")
    top = today.filter(pl.col("score") >= cutoff).with_columns(
        pl.col("score").rank(descending=True).alias("rank"))
    summary["top_decile"] = top.height
    picks = (top.filter(pl.col("adj_close") > pl.col("sma_50"))
             .with_columns((p.atr_stop * pl.col("atr_14") / pl.col("adj_close")).alias("stop_pct"))
             .sort("rank"))
    summary["above_50d"] = picks.height
    return picks, summary


def regime(features: pl.DataFrame, day: date, p: Params = P) -> tuple[bool, dict]:
    row = features.filter((pl.col("symbol") == p.regime_symbol) & (pl.col("session") == day))
    if row.is_empty() or row["sma_200"][0] is None:
        return False, {"spy_close": None, "spy_sma_200": None}
    c, s = row["adj_close"][0], row["sma_200"][0]
    return c > s, {"spy_close": c, "spy_sma_200": s}


def generate(features: pl.DataFrame, eligible: pl.DataFrame, day: date,
             earnings: dict[str, list[date]] | None = None, p: Params = P) -> tuple[list[Signal], dict]:
    """Signals for `day`. `features`: indicators.add_standard output (any symbols, bars <= day).
    `eligible`: the universe table for `day` (symbol, eligible, med_dollar_volume).
    `earnings`: symbol -> earnings sessions, or a lookup function (symbols, day) -> EarningsInfo
    (trading/data/earnings.py); None means the data is unavailable.
    Returns the signals and a summary of how many names each rule removed."""
    bull, reg = regime(features, day, p)
    summary = {"day": str(day), "regime_ok": bull, **reg}
    if p.use_regime and not bull:
        summary["note"] = "Market regime filter is off (SPY at or below its 200-day average): no new entries."
        return [], summary

    today = (features.filter(pl.col("session") == day)
             .join(eligible.filter("eligible").select("symbol", "med_dollar_volume"), on="symbol"))
    picks, counts = candidates(today, p)
    summary.update(counts)
    if picks.is_empty():
        summary["signals"] = 0
        return [], summary
    top_n = counts["top_decile"]

    entry_day = calendar.next_session(day)
    horizon = calendar.sessions(entry_day, calendar.add_sessions(day, p.earnings_buffer))
    if callable(earnings):                       # a lookup (trading.data.earnings.lookup): only the picks
        info = earnings(picks["symbol"].to_list(), day)
        dates, notes, unknown = info.dates, info.notes, info.unknown
    else:
        dates, notes, unknown = earnings, {}, set()
    signals, skipped_earnings = [], 0
    for r in picks.iter_rows(named=True):
        warnings = []
        if dates is None:
            warnings.append("Earnings dates not available: the 3-day earnings skip was NOT applied.")
        elif any(d in horizon for d in dates.get(r["symbol"], [])):
            skipped_earnings += 1
            continue
        if r["symbol"] in unknown:
            warnings.append(notes[r["symbol"]])
        stop_pct = r["stop_pct"]
        ref = r["close"]
        feats = {k: r[k] for k in ["score", "rank", "ret_60d_skip5", "vol_60d_skip5", "ret_20d",
                                    "sma_50", "atr_14", "rsi_14", "rel_volume_20d"]}
        signals.append(Signal(
            symbol=r["symbol"], strategy=NAME, version=VERSION,
            decision_session=day, decided_at=calendar.session_close_utc(day), entry_session=entry_day,
            reference_price=ref, stop_price=round(ref * (1 - stop_pct), 2),
            stop_distance_pct=round(100 * stop_pct, 2),
            exit_rules=[f"close below its {p.exit_sma}-day average",
                        f"close more than {p.atr_stop:g} ATR below the highest close since entry",
                        f"{p.max_hold} trading days after entry"],
            expected_holding="5-20 trading days",
            volatility_20d=r["vol_20d"], regime="bull (SPY above 200-day average)",
            liquidity_usd=r["med_dollar_volume"], features=feats,
            explanation=explain(r, int(r["rank"]), top_n, stop_pct, reg)
                        + ("" if r["symbol"] in unknown or r["symbol"] not in notes else " " + notes[r["symbol"]]),
            warnings=warnings,
        ))
    summary["skipped_earnings"] = skipped_earnings if dates is not None else None
    summary["earnings_unknown"] = len([s for s in signals if s.symbol in unknown])
    summary["signals"] = len(signals)
    return signals, summary


def explain(r: dict, rank: int, of: int, stop_pct: float, reg: dict) -> str:
    """Plain-English reason, built only from the recorded values. Prices are the real traded
    close; averages are compared as percentages, since they come from dividend-adjusted prices."""
    above = 100 * (r["adj_close"] / r["sma_50"] - 1)
    spy_above = 100 * (reg["spy_close"] / reg["spy_sma_200"] - 1)
    return (f"{r['symbol']} ranks #{rank} of {of} in the top 10% for steady momentum: "
            f"up {100 * r['ret_60d_skip5']:.1f}% over the 60 trading days ending a week ago, with "
            f"{100 * r['vol_60d_skip5']:.2f}% typical daily moves (score {r['score']:.2f}). "
            f"It closed at ${r['close']:.2f}, {above:.1f}% above its 50-day average, and the market is "
            f"in an uptrend (SPY {spy_above:.1f}% above its 200-day average). "
            f"Initial stop {100 * stop_pct:.1f}% below the close (3 x its average daily range).")


class SwingStrategy:
    """Strategy C v0.1 for the backtest engine: daily decisions, risk-sized entries."""

    def __init__(self, p: Params = P):
        self.p = p
        self.name = f"{NAME} {VERSION}"

    def exits(self, day, bars, positions, snap=None):
        out = {}
        for sym, pos in positions.items():
            b = bars.get(sym)
            if b is not None:
                why = exit_reason(b["adj_close"], b["sma_20"], pos.highest_adj_close, b["atr_14"], pos.held, self.p)
                if why:
                    out[sym] = why
        return out

    def entries(self, day, snap, positions, pending_exit, can_enter):
        from trading.strategies.base import entry_from_row, row
        if not can_enter:
            return []
        if self.p.use_regime:
            spy = row(snap, self.p.regime_symbol)
            if spy is None or spy["sma_200"] is None or not spy["adj_close"] > spy["sma_200"]:
                return []
        picks, _ = candidates(snap.filter(pl.col("eligible")), self.p)
        return [entry_from_row(r, f"rank {int(r['rank'])}", stop_pct=r["stop_pct"])
                for r in picks.iter_rows(named=True) if r["symbol"] not in positions]


def exit_reason(close: float, sma_20: float | None, highest_close_since_entry: float,
                atr_14: float | None, sessions_held: int, p: Params = P) -> str | None:
    """Why to exit after today's close, or None to keep holding. First matching rule wins."""
    if p.use_trailing_stop and atr_14 is not None and close < highest_close_since_entry - p.atr_stop * atr_14:
        return "trailing stop"
    if p.use_trend_exit and sma_20 is not None and close < sma_20:
        return "trend exit"
    if sessions_held >= p.max_hold:
        return "time exit"
    return None
