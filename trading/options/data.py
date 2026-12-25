"""Options data from Alpaca, free tier only. Read-only: nothing here can place an order.

Plain English, what the free keys give (checked 2026-12-23):
- The list of option contracts, including expired ones (status "inactive").
- Daily price bars for each contract (open, high, low, close, volume, VWAP) back to February 2024.
  These are prices of actual trades, not bid/ask quotes.
- Current bid/ask quotes and greeks ("indicative" feed). There is NO free history of bid/ask,
  so backtest costs use spreads measured from current quotes (see spreads.py).
- The real-time OPRA feed is refused ("OPRA agreement is not signed"); it is not needed.

Downloads are cached in storage/options/ so a backtest can be re-run without re-downloading.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from trading.config import PAPER_URL, STORAGE, secrets

CACHE = STORAGE / "options"
CONTRACTS_URL = PAPER_URL + "/v2/options/contracts"      # paper endpoint only
DATA_URL = "https://data.alpaca.markets/v1beta1/options"
FIRST_DATA_DAY = date(2024, 2, 1)                        # option bars start here on Alpaca
_last = [0.0]


def _get(url: str, params: dict, retries: int = 5) -> dict:
    s = secrets()
    s.require_alpaca()
    headers = {"APCA-API-KEY-ID": s.alpaca_api_key, "APCA-API-SECRET-KEY": s.alpaca_secret_key}
    full = url + "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    for attempt in range(retries):
        wait = 0.32 - (time.monotonic() - _last[0])       # stay under 200 requests a minute
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(full, headers=headers), timeout=40) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if attempt == retries - 1 or e.code not in (429, 500, 502, 503, 504):
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries - 1:
                raise
        time.sleep(2 ** attempt * 3)
    return {}


def _paged(url: str, params: dict, key: str) -> list | dict:
    out: list | dict = [] if key == "option_contracts" else {}
    token = None
    while True:
        page = _get(url, {**params, "page_token": token})
        chunk = page.get(key) or ([] if isinstance(out, list) else {})
        if isinstance(out, list):
            out.extend(chunk)
        else:
            for k, v in chunk.items():
                if isinstance(v, list):
                    out.setdefault(k, []).extend(v)
                else:
                    out[k] = v
        token = page.get("next_page_token")
        if not token:
            return out


def contracts(underlying: str, exp_from: date, exp_to: date, refresh: bool = False) -> list[dict]:
    """Every call and put on `underlying` expiring between the two dates, active or expired.
    Fields kept: symbol, type, strike, expiration."""
    path = CACHE / "contracts" / f"{underlying}_{exp_from}_{exp_to}.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text())
    rows = []
    for status in ("active", "inactive"):
        got = _paged(CONTRACTS_URL, {"underlying_symbols": underlying, "status": status,
                                     "expiration_date_gte": str(exp_from),
                                     "expiration_date_lte": str(exp_to), "limit": 10000},
                     "option_contracts")
        rows += [{"symbol": c["symbol"], "type": c["type"], "strike": float(c["strike_price"]),
                  "expiration": c["expiration_date"], "underlying": underlying} for c in got
                 if c.get("root_symbol", underlying) == underlying]   # skip adjusted (odd-lot) roots
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows))
    return rows


def expiry(occ_symbol: str) -> date:
    """Expiration date from a contract symbol such as XLF270122C00055000."""
    y, m, d = occ_symbol[-15:-13], occ_symbol[-13:-11], occ_symbol[-11:-9]
    return date(2000 + int(y), int(m), int(d))


def bars(symbols: list[str], start: date, end: date) -> dict[str, list[dict]]:
    """Daily bars per contract: list of {session, o, h, l, c, v, vw}. Cached per contract, so ask
    for a contract's whole life (first listing to expiry) to reuse the cache."""
    out, missing = {}, []
    for s in symbols:
        p = CACHE / "bars" / f"{s}.json"
        if p.exists():
            out[s] = json.loads(p.read_text())
        else:
            missing.append(s)
    # The free plan refuses today's option data ("OPRA agreement is not signed"): stop at yesterday.
    end = min(end, date.today() - timedelta(days=1))
    for i in range(0, len(missing), 100):
        chunk = missing[i:i + 100]
        got = _paged(DATA_URL + "/bars", {"symbols": ",".join(chunk), "timeframe": "1Day",
                                          "start": str(start), "end": str(end), "limit": 10000}, "bars")
        for s in chunk:
            rows = [{"session": b["t"][:10], "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"],
                     "v": b["v"], "vw": b.get("vw") or b["c"]} for b in got.get(s, [])]
            p = CACHE / "bars" / f"{s}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            if expiry(s) < date.today() - timedelta(days=1):   # only cache contracts that are finished
                p.write_text(json.dumps(rows))
            out[s] = rows
    return out


def snapshots(underlying: str, exp_from: date, exp_to: date, kind: str | None = None) -> dict:
    """Current indicative bid/ask, greeks and today's bar for each contract (free feed)."""
    return _paged(f"{DATA_URL}/snapshots/{underlying}",
                  {"feed": "indicative", "type": kind, "expiration_date_gte": str(exp_from),
                   "expiration_date_lte": str(exp_to), "limit": 1000}, "snapshots")
