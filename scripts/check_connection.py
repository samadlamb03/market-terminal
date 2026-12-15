"""Confirm the Alpaca PAPER keys work. Read-only: shows account status, places nothing.

Run:  python scripts/check_connection.py
"""
from alpaca.trading.client import TradingClient

from trading.config import secrets


def main() -> None:
    s = secrets()  # fails here if ALPACA_BASE_URL is anything but the paper endpoint
    s.require_alpaca()
    acct = TradingClient(s.alpaca_api_key, s.alpaca_secret_key, paper=True).get_account()
    print(f"Connected to Alpaca PAPER account {acct.account_number}")
    print(f"  status        {acct.status}")
    print(f"  equity        ${float(acct.equity):,.2f}")
    print(f"  buying power  ${float(acct.buying_power):,.2f}")
    print("Note: the platform's risk engine will use its own $10,000 allocation, not this balance.")


if __name__ == "__main__":
    main()
