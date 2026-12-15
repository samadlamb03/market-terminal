"""Alpaca PAPER broker and price data for the trend bot. Paper only: see trading/config.py,
which stops the program if ALPACA_BASE_URL is anything but the paper endpoint."""
from __future__ import annotations

from datetime import date

import polars as pl
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.trading.requests import MarketOrderRequest

from trading.config import PAPER_URL, secrets
from trading.data.alpaca_source import fetch_daily


class AlpacaPaper:
    def __init__(self):
        s = secrets()                      # raises if the URL is not the paper endpoint
        s.require_alpaca()
        assert s.alpaca_base_url == PAPER_URL
        self.c = TradingClient(s.alpaca_api_key, s.alpaca_secret_key, paper=True)

    def submit(self, symbol: str, side: str, qty: int, client_id: str) -> str:
        """Market order for the next open (Alpaca queues orders sent after the close).
        The client id makes a re-run harmless: Alpaca refuses a second order with the same id."""
        req = MarketOrderRequest(symbol=symbol, qty=qty, time_in_force=TimeInForce.DAY,
                                 side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
                                 client_order_id=client_id)
        try:
            return str(self.c.submit_order(req).id)
        except Exception:
            existing = self.c.get_order_by_client_id(client_id)   # already sent by an earlier run
            return str(existing.id)

    def order(self, order_id: str) -> dict:
        o = self.c.get_order_by_id(order_id)
        return {"status": o.status.value, "filled_qty": float(o.filled_qty or 0),
                "filled_avg_price": float(o.filled_avg_price or 0)}

    def positions(self) -> dict[str, float]:
        return {p.symbol: float(p.qty) for p in self.c.get_all_positions()}


def alpaca_bars(symbols: list[str], start: date) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(adjusted closes, raw closes): symbol, session, close."""
    cols = ["symbol", "session", "close"]
    return (fetch_daily(symbols, start, None, "all").select(cols),
            fetch_daily(symbols, start, None, "raw").select(cols))
