"""The standard signal record every strategy emits (docs/STRATEGIES.md, "Shared signal format").

A signal is a proposal, not an order. The risk engine (Phase 5) decides whether and how
much to trade. Expected return and probability stay None until a strategy has enough
out-of-sample trades to estimate them: no invented confidence scores.
"""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class Signal(BaseModel):
    symbol: str
    strategy: str
    version: str
    decision_session: date          # bars used: up to and including this session's close
    decided_at: datetime            # that session's close, UTC
    entry_session: date             # next session; entry at its open
    reference_price: float          # raw close on the decision session
    stop_price: float               # initial protective stop (raw price terms)
    stop_distance_pct: float
    exit_rules: list[str]
    expected_holding: str
    estimated_cost_bps: float | None = None   # from the cost table (Phase 4)
    volatility_20d: float
    regime: str
    liquidity_usd: float            # 20-day median dollar volume
    features: dict[str, float | None]
    explanation: str
    warnings: list[str] = []
    expected_return: float | None = None
    probability: float | None = None
