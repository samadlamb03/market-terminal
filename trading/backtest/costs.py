"""Trading cost model (docs/BACKTESTING.md, "Cost model").

Per side: half the bid-ask spread (from configs/costs.yaml, calibrated on real 09:31 ET
quotes by liquidity bucket) + slippage, + the SEC fee on sells. Commission is $0 at Alpaca.
`multiplier` scales everything for the 2x / 3x cost stress tests.
"""
from __future__ import annotations

from dataclasses import dataclass

import yaml

from trading.config import REPO_ROOT


@dataclass(frozen=True)
class CostModel:
    buckets: tuple[tuple[float, float], ...]   # (min dollar volume, half-spread bps), ascending
    slippage_bps: float
    sec_fee_bps: float
    multiplier: float = 1.0

    @classmethod
    def load(cls, multiplier: float = 1.0) -> "CostModel":
        cfg = yaml.safe_load((REPO_ROOT / "configs" / "costs.yaml").read_text())
        b = tuple(sorted((r["min_dollar_volume"], r["bps"]) for r in cfg["half_spread_bps"]))
        return cls(b, cfg["slippage_bps"], cfg["sec_fee_bps_on_sells"], multiplier)

    def half_spread_bps(self, dollar_volume: float | None) -> float:
        bps = self.buckets[0][1]                  # least liquid bucket if unknown
        for lo, v in self.buckets:
            if dollar_volume is not None and dollar_volume >= lo:
                bps = v
        return bps

    def buy_rate(self, dollar_volume: float | None) -> float:
        return self.multiplier * (self.half_spread_bps(dollar_volume) + self.slippage_bps) / 1e4

    def sell_rate(self, dollar_volume: float | None) -> float:
        return self.multiplier * (self.half_spread_bps(dollar_volume) + self.slippage_bps + self.sec_fee_bps) / 1e4
